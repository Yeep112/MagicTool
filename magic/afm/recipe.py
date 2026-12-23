"""AFM 處理紀錄：「整平 → 去刮痕 → 量台階」記成一條紀錄，一鍵套到整批檔案。

紀錄 = 校正參數（平面 / 多項式、逐行對齊、遮罩、去刮痕、歸零）＋ 怎麼量台階：
  line   同一條線（線的位置記成影像的相對位置 0–1，不同 pixel 數的影像也套得上）、線寬、平行線幾條、方法、邊緣不算
  boxes  同樣位置的平台框（基板 / flake）
  hist   不用畫線：高度分布分成兩群，兩群的峰值相差 = 台階（每張 flake 位置不一樣時用這個）
三點校正（點基板上三個點）每張位置不同：套到別張時改用平面校正，紀錄裡會寫。
存成 .afmrecipe.json（可以分享）。不碰 Tk。
"""
from __future__ import annotations

import json
import os
import time

import numpy as np

EXT = ".afmrecipe.json"
PROC_KEYS = ("level", "rows", "mask", "mask_thr", "mask_grow", "mask_invert", "scars", "zero", "iter", "three_r")
MODES = {"line": "同一條線（相同相對位置）", "boxes": "同樣位置的平台框", "hist": "自動：高度分布兩群相減（不用畫線）"}
LEVEL_NAMES = {"plane": "平面", "poly2": "二次曲面", "poly3": "三次曲面", "ring": "平面（只用 flake 周圍的基板）",
               "three": "三點", "none": "不整平"}
ROW_NAMES = {"none": "不校正", "median": "逐行中位數", "mean": "逐行平均", "poly1": "逐行一次多項式",
             "mdiff": "逐行相鄰差中位數"}


def _jsonable(v):
    if isinstance(v, (np.floating, float)):
        return None if not np.isfinite(v) else float(v)
    if isinstance(v, (np.integer, int)) and not isinstance(v, bool):
        return int(v)
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    return v


def make(params, meas, shape, name=""):
    """params：處理參數（afm_page.current_params）；meas：dict(mode, line, width, nlines, spacing, method, margin,
    stat, boxes, box_level)（pixel 座標，中心在 i + 0.5）；shape：(列, 行)。"""
    ny, nx = shape[:2]
    proc = {k: _jsonable(params.get(k)) for k in PROC_KEYS if k in params}
    note = []
    if proc.get("level") == "three":
        proc["level"] = "plane"
        note.append("三點校正每張位置不同：套到別張時改用平面校正")
    mode = meas.get("mode") if meas.get("mode") in MODES else "hist"
    m = {"mode": mode, "method": meas.get("method") or "baseline", "stat": meas.get("stat") or "median",
         "margin": _jsonable(meas.get("margin")), "width": int(meas.get("width") or 1),
         "nlines": int(meas.get("nlines") or 1), "spacing": _jsonable(meas.get("spacing"))}
    if m["method"] == "manual":
        m["method"] = "baseline"
        note.append("自己選的範圍每張不同：套到別張時改用「兩側基板拉成水平」")
    if mode == "line" and meas.get("line"):
        (c0, r0), (c1, r1) = meas["line"]
        m["line"] = [[c0 / nx, r0 / ny], [c1 / nx, r1 / ny]]
        if m["spacing"] is not None:
            m["spacing"] = float(m["spacing"]) / nx
    elif mode == "boxes" and meas.get("boxes"):
        m["boxes"] = [[k, c0 / nx, r0 / ny, c1 / nx, r1 / ny] for k, c0, r0, c1, r1 in meas["boxes"]]
        m["box_level"] = bool(meas.get("box_level", True))
    elif mode in ("line", "boxes"):
        m["mode"] = "hist"
        note.append("還沒有線 / 框：改用高度分布自動量")
    from .. import __version__
    return {"magic_afm_recipe": 1, "name": name or "處理紀錄 " + time.strftime("%m-%d %H:%M"), "process": proc,
            "measure": m, "note": note, "app": f"Magic Tool {__version__}", "saved": time.strftime("%Y-%m-%d %H:%M")}


def steps(rec):
    """給人看的一串步驟：[(名稱, 怎麼做)]。"""
    p, m = rec.get("process") or {}, rec.get("measure") or {}
    out = [("整平", LEVEL_NAMES.get(p.get("level"), p.get("level") or "平面")
            + ("、" + ROW_NAMES.get(p.get("rows"), str(p.get("rows"))) if p.get("rows") not in (None, "none") else "")
            + ("、遮住 flake" if p.get("mask") not in (None, "none") else ""))]
    out.append(("去刮痕", "開" if p.get("scars") else "關"))
    how = MODES.get(m.get("mode"), "")
    if m.get("mode") == "line":
        how += f"、線寬 {m.get('width', 1)}" + (f"、{m['nlines']} 條平行線" if m.get("nlines", 1) > 1 else "")
    elif m.get("mode") == "boxes":
        how += f"（{len(m.get('boxes') or [])} 個框）"
    out.append(("量台階", how))
    return out


def steps_text(rec):
    return " → ".join(f"{n}（{h}）" for n, h in steps(rec))


def save(path, rec):
    if not str(path).lower().endswith(".json"):
        path = str(path) + EXT
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
    return path


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except json.JSONDecodeError:
        raise ValueError(f"{os.path.basename(path)} 不是處理紀錄（JSON 格式不對）") from None
    if not isinstance(d, dict) or "magic_afm_recipe" not in d or not isinstance(d.get("process"), dict):
        raise ValueError(f"{os.path.basename(path)} 不是 Magic Tool 的 AFM 處理紀錄")
    return d


def _lines(m, shape):
    from . import measure as M
    ny, nx = shape[:2]
    (a, b), (c, d) = m["line"]
    line = ((a * nx, b * ny), (c * nx, d * ny))
    n = max(1, min(15, int(m.get("nlines") or 1)))
    if n == 1:
        return [(0, line)]
    sp = m.get("spacing")
    sp = float(sp) * nx if sp else max(int(m.get("width") or 1), 4)
    return M.parallel_lines(line, n, sp, shape) or [(0, line)]


def apply(img, rec):
    """一張影像（afm.io 讀進來的）套用紀錄 → dict(ok, h, s_h, n, how, log, reason)。"""
    from . import measure as M
    from . import process as PR
    p = dict(rec.get("process") or {})
    m = rec.get("measure") or {}
    z, mask, log = PR.process(img.data, p, {})
    out = {"ok": False, "h": np.nan, "s_h": np.nan, "n": 0, "how": m.get("mode", "hist"), "log": log, "reason": ""}
    mode = m.get("mode")
    if mode == "line" and m.get("line"):
        hs, ss = [], []
        for _, ((c0, r0), (c1, r1)) in _lines(m, z.shape):
            d, v = M.profile(z, (c0 - 0.5, r0 - 0.5), (c1 - 0.5, r1 - 0.5), int(m.get("width") or 1), img.dx, img.dy)
            st = M.profile_step(d, v, m.get("method") or "baseline", m.get("margin"), None, m.get("stat") or "median")
            if st.get("ok"):
                hs.append(abs(st["h"]))
                ss.append(st.get("s_h", np.nan))
            elif not out["reason"]:
                out["reason"] = st.get("reason", "")
        if hs:
            out.update(ok=True, h=float(np.mean(hs)), n=len(hs),
                       s_h=float(np.std(hs, ddof=1) / np.sqrt(len(hs))) if len(hs) > 1 else float(ss[0]))
        return out
    if mode == "boxes" and m.get("boxes"):
        ny, nx = z.shape
        boxes = [(k, a * nx - 0.5, b * ny - 0.5, c * nx - 0.5, d * ny - 0.5) for k, a, b, c, d in m["boxes"]]
        st = M.box_step(z, boxes, img.dx, img.dy, bool(m.get("box_level", True)), m.get("stat") or "median")
        if st.get("ok"):
            out.update(ok=True, h=abs(float(st["h"])), s_h=float(st.get("s_h", np.nan)), n=len(boxes))
        else:
            out["reason"] = st.get("reason", "")
        return out
    ht = M.histogram_thickness(z)
    if ht.get("ok"):
        out.update(ok=True, h=float(ht["thickness"]), n=1, how="hist")
    else:
        out["reason"] = ht.get("reason", "")
    return out


def batch(paths, rec, progress=None):
    """整批：每個檔案套同一條紀錄 → [dict(檔案, 台階, 誤差, …)]。讀不了或量不到的寫原因，不會中斷。"""
    from . import io as AIO
    rows = []
    for k, path in enumerate(paths):
        row = {"檔案": os.path.basename(path), "路徑": path}
        try:
            img = AIO.read(path)
            r = apply(img, rec)
            row.update({"通道": img.channel, "大小": f"{img.xreal:g}×{img.yreal:g} µm",
                        f"台階 ({img.unit})": r["h"] if r["ok"] else np.nan,
                        "誤差": r["s_h"] if r["ok"] else np.nan, "量法": MODES.get(r["how"], r["how"]),
                        "校正": " → ".join(r["log"]), "備註": "" if r["ok"] else (r["reason"] or "量不到")})
        except Exception as e:
            row["備註"] = f"讀不了：{e}"
        rows.append(row)
        if progress:
            progress(k + 1, len(paths))
    return rows


def summary(rows):
    """整批結果的平均、標準差（只算量得到的）。"""
    hs = [v for r in rows for k, v in r.items() if k.startswith("台階") and v is not None and np.isfinite(v)]
    if not hs:
        return {"n": 0, "mean": np.nan, "std": np.nan}
    return {"n": len(hs), "mean": float(np.mean(hs)), "std": float(np.std(hs, ddof=1)) if len(hs) > 1 else 0.0}


def height_files(folder_or_paths):
    """整批要量的檔：高度通道（Z Height / Topography / .gwy / NanoScope），同一個掃描只取 Forward（Backward 是同一個地方）。"""
    from . import io as AIO
    paths = AIO.list_files(folder_or_paths) if isinstance(folder_or_paths, str) else list(folder_or_paths)
    out = []
    for p in paths:
        n = AIO.parse_name(p)
        ch = n["channel"].lower()
        if (AIO.is_multi(p) or "height" in ch or "topo" in ch) and n["dir"] != "Backward":
            out.append(p)
    return out


def write_csv(path, rows):
    import csv
    cols = []
    for r in rows:
        for k in r:
            if k not in cols and k != "路徑":
                cols.append(k)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if (isinstance(v, float) and not np.isfinite(v)) else v) for k, v in r.items()})
    return path


def to_snapshot(rec, shape):
    """紀錄 → AFM 頁的設定（afm_page.apply_snapshot 用）：線、框換回這張影像的 pixel。"""
    ny, nx = shape[:2]
    p, m = dict(rec.get("process") or {}), rec.get("measure") or {}
    mode = {"line": "line", "boxes": "boxes"}.get(m.get("mode"), "rect")
    snap = {"params": p, "mode": mode, "width": m.get("width"), "nlines": m.get("nlines"),
            "step_method": m.get("method"), "stat": m.get("stat"), "box_level": m.get("box_level"),
            "spacing": "" if m.get("spacing") is None else f"{float(m['spacing']) * nx:g}",
            "margin": "" if m.get("margin") is None else f"{float(m['margin']):g}"}
    if m.get("line"):
        (a, b), (c, d) = m["line"]
        snap["line"] = [[a * nx, b * ny], [c * nx, d * ny]]
    if m.get("boxes"):
        snap["boxes"] = [[k, a * nx, b * ny, c * nx, d * ny] for k, a, b, c, d in m["boxes"]]
    if mode == "rect":
        snap["rect"] = [0, 0, nx - 1, ny - 1]
    return snap
