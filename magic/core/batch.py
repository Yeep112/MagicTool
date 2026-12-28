"""整批：同一個分析（同一組參數＝分析範本）套到很多個檔案，每個檔案一列 → 摘要表。

像 Origin 的 Analysis Template ＋ Batch Processing：
‧ 每個檔案分開跑一次（用 Agg 的 Figure，不碰 Tk：可以在背景執行緒跑，介面不會卡）
‧ 每個檔案的結果表（例如 R–T 的 Tc 表）接在一起，前面加「檔案」欄 → summary.csv
‧ 可以順便每個檔存一張圖；讀不了、算不了的檔案記在 errors，不會整批停下來
‧ 同一個資料夾寫「方法.txt」與 batch.json（參數、檔案指紋）
"""
from __future__ import annotations

import json
import os
import time
import traceback
from pathlib import Path

from .lazy import pd

from .registry import Item

TEMPLATE_KEYS = ("name", "analysis", "params")


class Cancelled(Exception):
    pass


def make_template(name, analysis_name, texts):
    """分析範本 = 名稱 ＋ 分析 ＋ 參數文字（和參數面板一樣的格式）。"""
    return {"name": str(name).strip(), "analysis": str(analysis_name),
            "params": {k: v for k, v in (texts or {}).items() if not str(k).startswith("_")},
            "time": time.strftime("%Y-%m-%d %H:%M")}


def upsert_template(lst, tpl):
    """同名的取代，否則加到最前面。回傳新的清單。"""
    lst = [t for t in (lst or []) if isinstance(t, dict) and t.get("name") != tpl["name"]]
    return [tpl] + lst


def summary_rows(path, res):
    """一個檔案的結果 → 摘要表的幾列（第一個結果表；沒有表就用 summary 裡的數值）。"""
    name = os.path.basename(str(path))
    tables = getattr(res, "tables", None) or {}
    for tname, df in tables.items():
        if isinstance(df, pd.DataFrame) and len(df):
            out = df.copy()
            if "檔案" in out.columns:                 # 結果表本來就有檔案欄（檔名去掉副檔名）：換成完整檔名
                out["檔案"] = name
            else:
                out.insert(0, "檔案", name)
            return out
    summ = getattr(res, "summary", None) or {}
    row = {"檔案": name}
    for k, v in summ.items():
        if isinstance(v, (int, float, str)) or v is None:
            row[str(k)] = v
    return pd.DataFrame([row])


def run_file(analysis, path, params, style=None, fig_path=None, dpi=120, edits=None, progress=None):
    """一個檔案跑一次分析 → (摘要列 DataFrame, Result)。背景執行緒可以用。"""
    import matplotlib
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from ..readers import load
    from .plotstyle import PLOT_CYCLE, apply_style
    ds = load(path)
    items = [Item(str(path), os.path.splitext(os.path.basename(str(path)))[0], PLOT_CYCLE[0], ds)]
    if edits:
        from ..raman.edits import apply_all
        apply_all(items, edits)
    from .columns import fix_params
    params, col_notes = fix_params(analysis.params, params, items)
    data = analysis.compute(items, dict(params), progress or (lambda *a, **k: None)) if analysis.compute else None
    with matplotlib.rc_context():
        fig = Figure(figsize=(7.0, 4.6), dpi=100, layout="constrained")
        from . import figlook
        figlook.mark(fig)
        FigureCanvasAgg(fig)
        res = analysis.func(fig, items, dict(params), data)
        res.warnings = list(res.warnings) + col_notes
        if style:
            apply_style(fig, style)
        from . import figlang
        figlang.sync(fig, protect=[items[0].label])
        if style:
            figlook.words(fig, style.get("look"))
        if fig_path:
            fig.savefig(fig_path, dpi=dpi)
    return summary_rows(path, res), res


def run_batch(instrument, analysis, paths, params, out_root, version, texts=None, labels=None, style=None,
              save_figs=True, edits=None, progress=None, cancelled=None, dpi=120):
    """整批跑。progress(k, n, 檔名)、cancelled() → True 就停。回傳 dict(out, table, errors, n_ok)。"""
    from . import method as MT
    from .records import file_info, safe_name
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(out_root) / safe_name(instrument) / f"{stamp}_整批_{safe_name(analysis.name, 40)}"
    k = 1
    while out.exists():
        k += 1
        out = out.with_name(f"{stamp}_整批_{safe_name(analysis.name, 40)}_{k}")
    out.mkdir(parents=True)
    figdir = out / "figures"
    if save_figs:
        figdir.mkdir()
    frames, errors = [], []
    n = len(paths)
    for i, path in enumerate(paths):
        if cancelled is not None and cancelled():
            errors.append({"檔案": "（使用者停止）", "原因": f"跑了 {i} / {n} 個"})
            break
        if progress:
            progress(i, n, os.path.basename(str(path)))
        try:
            fp = figdir / f"{safe_name(os.path.splitext(os.path.basename(str(path)))[0], 60)}.png" if save_figs else None
            ed = {kk: v for kk, v in (edits or {}).items() if os.path.normcase(os.path.normpath(kk))
                  == os.path.normcase(os.path.normpath(str(path)))}
            rows, res = run_file(analysis, path, params, style, fp, dpi, ed or None)
            warns = [str(w) for w in (getattr(res, "warnings", None) or [])]
            from .confidence import verdict
            level = verdict(res)[1]
            if len(rows) and (warns or level):
                rows = rows.copy()
                if level:
                    rows["檢查"] = level
                if warns:
                    rows["注意"] = "；".join(warns[:3])
            frames.append(rows)
        except Exception as e:
            errors.append({"檔案": os.path.basename(str(path)), "原因": f"{type(e).__name__}: {e}",
                           "_tb": traceback.format_exc(limit=4)})
    if progress:
        progress(n, n, "")
    table = pd.concat(frames, ignore_index=True, sort=False) if frames else pd.DataFrame(columns=["檔案"])
    table.to_csv(out / "summary.csv", index=False, encoding="utf-8-sig")
    if errors:
        pd.DataFrame([{k: v for k, v in e.items() if not k.startswith("_")} for e in errors]) \
            .to_csv(out / "errors.csv", index=False, encoding="utf-8-sig")
    srcs = [file_info(p) for p in paths]
    (out / "方法.txt").write_text(
        MT.method_text(instrument, analysis.name, texts or params, version, srcs, labels)
        + f"\n整批：{len(frames)} / {n} 個檔案成功" + (f"，{len(errors)} 個沒有結果（errors.csv）" if errors else "") + "\n",
        encoding="utf-8")
    rec = {"software": "Magic Tool", "version": version, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
           "instrument": instrument, "analysis": analysis.name, "params": texts or params, "sources": srcs,
           "n_ok": len(frames), "errors": [{k: v for k, v in e.items() if not k.startswith("_")} for e in errors]}
    from .records import stamp_result
    rec = stamp_result(rec, version)                      # v0.52：schema 2
    (out / "batch.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return {"out": out, "table": table, "errors": errors, "n_ok": len(frames), "n": n}
