"""更新的通用小工具：版本號比較、release.json 讀寫、更新說明、GitHub 網址、下載。

做什麼
  parse_version("v0.52.0") → (0, 52, 0)            比版本用（字串比會把 0.100 排在 0.52 前面）
  read_release(path) / write_release(data, path)   release.json（讀不到 → 版本 "0"）
  push_history(rel) / all_notes(rel) / notes_since(遠端, 目前版本)   更新說明（同事跳過好幾版時一次列出）
  manifest_url(repo, branch) / zip_url(repo, branch)                GitHub 上的 release.json、整包 zip
  http_get(url, timeout, user_agent)                                 下載（不快取）

不在這裡的：收更新 / 發佈的流程，和「沒通過雲端測試不能發佈」那道關卡（在各軟體自己的 updater 裡，
例如 magic/updater.py；那是發佈的安全關卡，要改要另外確認）。

依賴：只有標準函式庫。
"""
from __future__ import annotations

import json
import urllib.request


def parse_version(v):
    out = []
    for part in str(v).lstrip("vV").split("."):
        num = "".join(ch for ch in part if ch.isdigit())
        out.append(int(num) if num else 0)
    while len(out) < 3:
        out.append(0)
    return tuple(out)


def read_release(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"version": "0", "repo": "", "branch": "main", "notes": []}


def write_release(data, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def push_history(rel, keep=60):
    """換版本號之前，把目前這一版的說明移到 history（最新的在前面）。"""
    cur = {k: rel.get(k) for k in ("version", "date", "notes") if rel.get(k) is not None}
    if not cur.get("version"):
        return rel
    hist = [h for h in rel.get("history", []) if h.get("version") != cur["version"]]
    rel["history"] = ([cur] + hist)[:keep]
    return rel


def all_notes(rel):
    """[(版本, 日期, [說明…])]，最新的在前面。"""
    out = [(rel.get("version", "?"), rel.get("date", ""), rel.get("notes", []))]
    out += [(h.get("version", "?"), h.get("date", ""), h.get("notes", [])) for h in rel.get("history", [])
            if h.get("version") != rel.get("version")]
    return out


def notes_since(remote, current):
    """遠端 release.json 裡，比 current 新的每一版說明。"""
    return [(v, d, n) for v, d, n in all_notes(remote or {}) if parse_version(v) > parse_version(current)]


def manifest_url(repo, branch="main"):
    return f"https://raw.githubusercontent.com/{repo}/{branch}/release.json"


def zip_url(repo, branch="main"):
    return f"https://github.com/{repo}/archive/refs/heads/{branch}.zip"


def http_get(url, timeout=10, user_agent="YeepTool-updater"):
    req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()
