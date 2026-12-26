"""只有擁有者的電腦（發佈私鑰對得上，見 ownerkey.py）才給 AI 的資訊：雲端測試結果、收到的審查建議、診斷紀錄。

都在連線的執行緒裡做（不碰 Tk）；網路只問 GitHub 的公開 API（沒登入一小時 60 次，一次呼叫用 5–8 次）。
送出去之前把試算表網址、token、金鑰樣子的長字串遮掉。
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request

MAX_TEXT = 4000

_SECRET = [
    (re.compile(r"https://script\.google\.com/\S+"), "https://script.google.com/（已遮掉）"),
    (re.compile(r"https://docs\.google\.com/spreadsheets/\S+"), "https://docs.google.com/spreadsheets/（已遮掉）"),
    (re.compile(r"(?i)\b(token|key|secret|password|passwd|sheet_token|gsheet_key)(\s*[=:]\s*)\S+"), r"\1\2（已遮掉）"),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,})"), "（已遮掉）"),
    (re.compile(r"\b[A-Za-z0-9_\-]{40,}\b"), "（長字串已遮掉）"),
]


def redact(text):
    s = str(text or "")
    for pat, rep in _SECRET:
        s = pat.sub(rep, s)
    return s


def _cut(text, n=MAX_TEXT):
    t = str(text or "")
    return t if len(t) <= n else t[:n] + f"\n…（後面還有 {len(t) - n} 字）"


def _tail_lines(path, n):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(size - 200_000, 0))
            data = f.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    lines = data.splitlines()[-n:]
    return redact("\n".join(lines))


def _head_tail(text, head, tail):
    """前 head 行 + 最後 tail 行（中間寫省略幾行）：沒過的說明，錯誤訊息在最前面、畫面狀態在最後面，兩頭都要看得到。"""
    lines = str(text or "").splitlines()
    if len(lines) <= head + tail:
        return "\n".join(lines)
    return "\n".join(lines[:head] + [f"…（中間省略 {len(lines) - head - tail} 行）"] + lines[-tail:])


RECEIVE_MARKS = ("✗", "TkStuck", "速度基準", "這台電腦現在", "開機", "先看這個")


def _marks(text, limit=40):
    """收更新紀錄裡最要緊的幾行（沒過的項目、電腦當下的速度和開機多久）：只看最後一段會漏掉前面的。"""
    out = [ln for ln in str(text or "").splitlines() if any(k in ln for k in RECEIVE_MARKS)]
    return "\n".join(out[-limit:])


def _get_json(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "MagicTool-ai", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _runs(repo, sha, get_json):
    """某個 commit 的雲端測試：每一台的結果；沒通過的附上 GitHub 標出來的錯誤。"""
    data = get_json(f"https://api.github.com/repos/{repo}/commits/{sha}/check-runs?per_page=100")
    out = []
    for r in data.get("check_runs", []):
        item = {"name": r.get("name"), "status": r.get("status"), "conclusion": r.get("conclusion"),
                "url": r.get("html_url")}
        if r.get("conclusion") == "failure" and (r.get("output") or {}).get("annotations_count"):
            try:
                ann = get_json(f"https://api.github.com/repos/{repo}/check-runs/{r['id']}/annotations")
                item["errors"] = [redact(_cut(a.get("message", ""), 1500)) for a in ann[:8]]
            except Exception:
                pass
        out.append(item)
    return out


def ci_results(get_json=None, repo=None):
    """pending（Claude 準備好、還沒發佈的）和 main（已發佈）的雲端測試，以及 pending → main PR 的審查建議。"""
    from .. import updater
    get_json = get_json or _get_json
    rel = updater.read_release()
    repo = repo or rel.get("repo", "")
    if not repo:
        return {"text": "release.json 沒有寫 repo，讀不到雲端測試"}
    res = {"repo": repo, "actions": updater.actions_url(repo)}
    try:
        info = updater.pending_info(repo=repo, get_json=get_json,
                                    ci=lambda r, s: ("（下面 pending_runs）", ""))
    except Exception as e:
        info = None
        res["pending_error"] = f"讀不到 pending：{e}"
    if info:
        res["pending"] = {"version": info.get("version"), "ahead_of_main": info.get("ahead"), "sha": info.get("sha"),
                          "notes": info.get("notes")}
        if info.get("sha"):
            try:
                res["pending_runs"] = _runs(repo, info["sha"], get_json)
            except Exception as e:
                res["pending_runs_error"] = str(e)
        pr = info.get("pr")
        if pr and pr.get("number"):
            res["pr"] = {"number": pr["number"], "url": pr.get("url"), "title": pr.get("title")}
            res["review"] = review_comments(repo, pr["number"], get_json)
    elif "pending_error" not in res:
        res["pending"] = None
        res["text"] = "沒有待發佈的更新（pending 和 main 一樣）"
    try:
        main = get_json(f"https://api.github.com/repos/{repo}/commits/{rel.get('branch', 'main')}")
        res["main"] = {"sha": main.get("sha"), "message": _cut((main.get("commit") or {}).get("message", ""), 300)}
        res["main_runs"] = _runs(repo, main["sha"], get_json)
    except Exception as e:
        res["main_error"] = str(e)
    return res


def review_comments(repo, number, get_json):
    """PR 上收到的建議：AI 程式審查、留言（整體的和寫在某一行的）。"""
    out = []
    for kind, url in (("審查", f"https://api.github.com/repos/{repo}/pulls/{number}/reviews"),
                      ("留言", f"https://api.github.com/repos/{repo}/issues/{number}/comments"),
                      ("程式碼上的意見", f"https://api.github.com/repos/{repo}/pulls/{number}/comments")):
        try:
            items = get_json(url + "?per_page=50")
        except Exception as e:
            out.append({"kind": kind, "error": str(e)})
            continue
        for it in items if isinstance(items, list) else []:
            body = (it.get("body") or "").strip()
            if not body:
                continue
            c = {"kind": kind, "by": (it.get("user") or {}).get("login"), "time": it.get("submitted_at") or
                 it.get("created_at"), "text": redact(_cut(body, 3000))}
            if it.get("path"):
                c["where"] = f"{it['path']}:{it.get('line') or it.get('original_line') or ''}"
            out.append(c)
    return out[-40:]


def diagnostics():
    """這台電腦的診斷紀錄：環境、錯誤 / 閃退 / 卡頓紀錄、最近一次收更新與自我測試、流暢度。"""
    from ..core import report
    from ..core.settings import data_dir, log_dir
    logs = log_dir()
    res = {"environment": redact(report.environment())}
    for name, n in (("error.log", 80), ("crash.log", 60), ("app.log", 60), ("stall.log", 30), ("startup.log", 40),
                    ("receive.log", 60), ("ai.log", 30)):
        t = _tail_lines(logs / name, n)
        if t:
            res[name] = _cut(t, 6000)
    st = logs / "selftest_fail.txt"
    if st.is_file():
        res["selftest_fail"] = _cut(_head_tail(_tail_lines(st, 400) or "", 30, 40), 9000)   # v0.92：開頭的錯誤訊息也給
    rm = _marks(_tail_lines(logs / "receive.log", 600) or "")
    if rm:
        res["receive_marks"] = _cut(rm, 4000)
    try:
        from .. import updater
        rr = updater.read_receive_result()
        if rr:
            res["last_receive"] = rr
    except Exception:
        pass
    ph = data_dir() / "perf_history.csv"
    if ph.is_file():
        rows = ph.read_text(encoding="utf-8", errors="replace").splitlines()
        res["perf_history"] = "\n".join(rows[:1] + rows[1:][-10:])
    res["time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    return res
