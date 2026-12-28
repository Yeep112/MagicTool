"""v0.74.0：樣品頁看到量測結果。找 Magic Tool 和 LowTempAnalysis 存的結果檔，挑出這顆樣品的，抽出重要數字。

結果檔（兩個軟體同一個格式 magic-sample-result，見 docs/shared-code.md）
  Magic Tool      「匯出」資料夾裡的 result.json（輸出資料夾 / 機台 / 時間_分析 / result.json）；
                  v0.74.0 起多存 "card"：[[名稱, 數值, 補充], …]，舊的只有 "summary"
  LowTempAnalysis 存圖時一起存的 *.mtres.json（"results": {"cards": [{"label", "value"}]}）；
                  放在使用者選的資料夾，最後一次選的記在 LowTempAnalysis 的 gui_settings.json "result_dir"（只讀）

做什麼
  folders(output_root, extra)        要找的資料夾：Magic Tool 輸出、LowTempAnalysis 最後存結果的資料夾、extra（樣品資料夾、各機台資料夾）
  scan(label, folders, paths=())     這顆樣品的結果（新的在前；paths = 另外記下的結果檔）→ [dict(path, app, analysis, time, values, sources)]
  highlights(entries)                Tc、RRR、Hc2、ξ、n、μ、hBN 厚度…：每種取最新的一個 → [(名稱, 數值, 來自哪個分析, 時間)]

怎麼算「這顆樣品的」：樣品編號（前後不是數字或英文字母）出現在結果檔名、上一層資料夾名、來源檔名、
LowTempAnalysis 的資料庫檔名或量測描述裡。

只用標準函式庫（量測電腦 Python 3.9）。讀過的檔依修改時間快取，不會每次重讀。
"""
from __future__ import annotations

import json
import os
import re
import sys

MT_NAME = "result.json"
LTA_EXT = ".mtres.json"
MAX_BYTES = 2 * 1024 * 1024
MAX_DEPTH = 3
MAX_CACHE = 4000
_cache = {}                     # path → (mtime, 摘要 dict 或 None)

# 重要數字：(顯示名稱, 認卡片名稱的正則)；照這個順序列
KEYS = [
    ("Tc", r"^\s*T\s*_?c\b|臨界溫度"),
    ("RRR", r"\bRRR\b"),
    ("Hc2(0)", r"H\s*_?c2|Bc2"),
    ("ξ(0)", r"ξ|相干長度|coherence"),
    ("d", r"^\s*d\s*$|超導層厚|厚度 d"),
    ("γ", r"^\s*γ\s*$|異向"),
    ("n", r"^\s*n\s*(\(|（|$)|^\s*n1?\b|載子濃度"),
    ("μ", r"^\s*μ|遷移率|mobility"),
    ("T_BKT", r"BKT"),
    ("Ic", r"\bI\s*_?c\b|臨界電流"),
    ("m*", r"m\*|有效質量"),
    ("T_D", r"T_D|Dingle"),
    ("Hc", r"^\s*H\s*_?c\s*$|H_c,10%|矯頑場"),
    ("Mr", r"^\s*Mr\s*$|殘磁"),
    ("Ms", r"^\s*Ms\s*$|飽和磁矩"),
    ("lφ", r"lφ|l_phi|相位相干"),
    ("hBN", r"hBN"),
]
_KEY_RE = [(k, re.compile(p, re.I)) for k, p in KEYS]


def lta_base_dir(env=None, platform=None, home=None):
    """LowTempAnalysis 的設定資料夾（和它 lta/core/paths.py 的 base_dir 一樣）。"""
    env = os.environ if env is None else env
    platform = platform or sys.platform
    home = home or os.path.expanduser("~")
    if env.get("LOCALAPPDATA"):
        return os.path.join(env["LOCALAPPDATA"], "LowTempAnalysis")
    if platform == "darwin":
        return os.path.join(home, "Library", "Application Support", "LowTempAnalysis")
    return os.path.join(home, ".local", "share", "LowTempAnalysis")


def lta_result_dir(base=None):
    """LowTempAnalysis 最後一次存結果檔的資料夾（讀它的 gui_settings.json，不改）。沒有 → None。"""
    p = os.path.join(base or lta_base_dir(), "gui_settings.json")
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f).get("result_dir")
    except (OSError, ValueError, AttributeError):
        return None
    return d if d and os.path.isdir(d) else None


def folders(output_root=None, extra=(), lta_base=None):
    out = []
    for f in [output_root, lta_result_dir(lta_base)] + list(extra or ()):
        if f and os.path.isdir(str(f)):
            f = os.path.normpath(str(f))
            if os.path.normcase(f) not in {os.path.normcase(x) for x in out}:
                out.append(f)
    return out


def _pat(label):
    lab = str(label or "").strip()
    return re.compile(rf"(?<![0-9A-Za-z]){re.escape(lab)}(?![0-9A-Za-z])", re.I) if len(lab) >= 2 else None


def _short(v, n=40):
    s = str(v).strip()
    return s if len(s) <= n else s[:n - 1] + "…"


def _fmt(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        if v != v:                                     # NaN
            return None
        return f"{v:.4g}"
    if isinstance(v, str) and v.strip() and len(v) <= 40:
        return v.strip()
    return None


def summarize(path, rec):
    """結果檔內容 → 摘要。不是結果檔 → None。"""
    if not isinstance(rec, dict):
        return None
    prov = rec.get("provenance") if isinstance(rec.get("provenance"), dict) else {}
    lta = isinstance(rec.get("results"), dict) or path.endswith(LTA_EXT)
    if lta:
        an = rec.get("analysis")
        name = an.get("name", "") if isinstance(an, dict) else str(an or "")
        vals = []
        for c in (rec.get("results") or {}).get("cards") or []:
            if isinstance(c, dict) and c.get("label"):
                vals.append((_short(c["label"], 24), _short(c.get("value", ""))))
        t = str(rec.get("created") or "")[:16].replace("T", " ")
        srcs = [os.path.basename(str(prov.get("db_path") or ""))]
        app = prov.get("app") or "LowTempAnalysis"
    else:
        if rec.get("format") not in (None, "magic-sample-result") or "analysis" not in rec:
            return None
        name = str(rec.get("analysis") or "")
        vals = []
        for c in rec.get("card") or []:
            if isinstance(c, (list, tuple)) and len(c) >= 2:
                vals.append((_short(c[0], 24), _short(c[1])))
        if rec.get("trust") == "check":                  # v0.123：匯出時軟體有提醒要看一下 → 數字後面留著 ⚠（報告、清單看得到）
            vals = [(k, f"{v} ⚠") for k, v in vals]
        if not vals:                                   # v0.74.0 以前的檔：從 summary 挑純量
            for k, v in (rec.get("summary") or {}).items():
                fv = _fmt(v)
                if fv is not None:
                    vals.append((_short(k, 24), fv))
                if len(vals) >= 6:
                    break
        t = str(rec.get("time") or "")[:16]
        srcs = []
        for s in rec.get("sources") or []:
            p = s.get("path") or s.get("name") if isinstance(s, dict) else s
            if p:
                srcs.append(os.path.basename(str(p)))
        app = prov.get("app") or rec.get("software") or "Magic Tool"
        if rec.get("instrument"):
            name = f"{rec['instrument']}：{name}"
    hay = [os.path.basename(path), os.path.basename(os.path.dirname(path))] + srcs
    hay += [str(v) for k, v in (prov.get("params") or {}).items() if k in ("exp_name", "sample", "label")]
    return dict(path=path, folder=os.path.dirname(path), app=str(app), analysis=_short(name, 60), time=t,
                values=vals[:8], sources=srcs[:20], hay=hay)


def _load(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    hit = _cache.get(path)
    if hit and hit[0] == st.st_mtime:
        return hit[1]
    info = None
    if st.st_size <= MAX_BYTES:
        try:
            with open(path, encoding="utf-8") as f:
                info = summarize(path, json.load(f))
        except (OSError, ValueError):
            info = None
    if info is not None:
        info["mtime"] = st.st_mtime
    if len(_cache) > MAX_CACHE:              # v0.79：不要無限制長大（掃過很多資料夾時）
        _cache.clear()
    _cache[path] = (st.st_mtime, info)
    return info


def candidates(folder, depth=MAX_DEPTH, limit=5000):
    """資料夾裡的結果檔路徑（最多往下 depth 層）。"""
    out = []
    base = folder.rstrip(os.sep).count(os.sep)
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        if root.count(os.sep) - base >= depth:
            dirs[:] = []
        for fn in files:
            if fn == MT_NAME or fn.endswith(LTA_EXT):
                out.append(os.path.join(root, fn))
                if len(out) >= limit:
                    return out
    return out


def scan(label, folder_list, limit=50, paths=()):
    """paths：另外記下的結果檔（匯出時存到別的資料夾的，見 samples_page 的 results_log）。"""
    pat = _pat(label)
    if pat is None:
        return []
    seen, out = set(), []
    groups = [list(paths or ())] + [candidates(f) for f in (folder_list or [])]
    for group in groups:
        for p in group:
            key = os.path.normcase(os.path.abspath(p))
            if key in seen:
                continue
            seen.add(key)
            info = _load(p)
            if info and any(pat.search(h or "") for h in info["hay"]):
                out.append(info)
    out.sort(key=lambda d: (d["time"], d.get("mtime", 0)), reverse=True)
    return out[:limit]


def key_of(name):
    for k, rx in _KEY_RE:
        if rx.search(str(name)):
            return k
    return None


def highlights(entries, n=8):
    """每種重要數字取最新的一個（entries 已經新的在前）。"""
    got = {}
    for e in entries:
        for name, val in e["values"]:
            k = key_of(name)
            if k and k not in got and str(val).strip() not in ("", "—", "-", "nan"):
                got[k] = (k, str(val), e["analysis"], e["time"])
    order = [k for k, _ in KEYS]
    return [got[k] for k in order if k in got][:n]


def clear_cache():
    _cache.clear()
