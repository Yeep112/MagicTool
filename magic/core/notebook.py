"""分析筆記：每個資料夾一份（Markdown），跟著資料走；自己的想法和 AI 的建議都寫在這裡。

‧ 檔案：資料夾裡的「Magic Tool 筆記.md」（資料夾不能寫入、或是蝕刻紀錄這種沒有資料夾的 → 使用者資料夾的 notes/）。
‧ 附的圖存在旁邊的「筆記圖」資料夾。原始資料檔不會被改到。
‧ 格式（可以直接用文字編輯器看、改）：每一筆以「## 時間｜作者｜機台｜分析」開頭，下面幾行「- 檔案：…」
  「- 參數：…」「- 圖：…」，空一行之後是內容。作者是「我」或「🤖 AI」（AI 寫的會標出來）。
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

NAME = "Magic Tool 筆記.md"
FIG_DIR = "筆記圖"
SEP = "｜"
ME, AI = "我", "🤖 AI"
HEAD = "## "
_LOCK = threading.Lock()               # 筆記視窗（背景）和 AI 連線（另一個執行緒）可能同時寫同一份


@dataclass
class Entry:
    time: str                                  # 2026-12-02 10:30:15（同一份筆記裡當作編號）
    author: str = ME
    page: str = ""
    analysis: str = ""
    files: list = field(default_factory=list)
    params: dict = field(default_factory=dict)
    figure: str = ""                           # 相對於筆記檔的路徑（筆記圖/xxx.png）
    text: str = ""

    @property
    def by_ai(self):
        return self.author != ME


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def writable(folder):
    return bool(folder) and os.path.isdir(folder) and os.access(folder, os.W_OK)


def notes_path(folder, key):
    """這個資料夾的筆記檔。資料夾不能寫入（唯讀的共用資料夾）或沒有資料夾 → 使用者資料夾的 notes/。"""
    if writable(folder):
        return Path(folder) / NAME
    from .settings import data_dir
    base = data_dir() / "notes"
    if folder:
        h = hashlib.sha1(os.path.normcase(os.path.abspath(folder)).encode("utf-8")).hexdigest()[:10]
        return base / f"{key}-{Path(folder).name or 'folder'}-{h}.md"
    return base / f"{key}.md"


def _esc(line):
    return "\\" + line if line.startswith(("#", "- 檔案：", "- 參數：", "- 圖：")) else line


def _unesc(line):
    return line[1:] if line.startswith("\\") and line[1:].startswith(("#", "- 檔案：", "- 參數：", "- 圖：")) else line


def render(entries, title=""):
    out = [f"# Magic Tool 分析筆記：{title}" if title else "# Magic Tool 分析筆記", "",
           "> 由 Magic Tool 寫入，也可以直接用文字編輯器修改。每一筆以「## 時間｜作者｜機台｜分析」開頭；"
           "作者是「🤖 AI」的是 AI 寫的建議。", ""]
    for e in sorted(entries, key=lambda x: x.time):
        out.append(HEAD + SEP.join([e.time, e.author or ME, e.page or "", e.analysis or ""]))
        if e.files:
            out.append("- 檔案：" + "、".join(str(f) for f in e.files))
        if e.params:
            out.append("- 參數：" + "；".join(f"{k} = {v}" for k, v in e.params.items()))
        if e.figure:
            out.append(f"- 圖：![]({e.figure.replace(os.sep, '/')})")
        out.append("")
        body = (e.text or "").rstrip("\n")
        if body:
            out.extend(_esc(ln) for ln in body.splitlines())
            out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def parse(text):
    """筆記檔 → [Entry]。看不懂的開頭（標題、說明）略過；使用者自己用編輯器加的段落也盡量讀進來。"""
    entries, cur, body, meta_done = [], None, [], False

    def close():
        if cur is not None:
            cur.text = "\n".join(_unesc(x) for x in body).strip("\n")
            entries.append(cur)
    for ln in str(text).splitlines():
        if ln.startswith(HEAD):
            close()
            parts = ln[len(HEAD):].split(SEP)
            parts += [""] * (4 - len(parts))
            cur = Entry(time=parts[0].strip(), author=parts[1].strip() or ME, page=parts[2].strip(),
                        analysis=SEP.join(parts[3:]).strip())
            body, meta_done = [], False
            continue
        if cur is None:
            continue
        if not meta_done:
            if ln.startswith("- 檔案："):
                cur.files = [x for x in ln[len("- 檔案："):].split("、") if x]
                continue
            if ln.startswith("- 參數："):
                for kv in ln[len("- 參數："):].split("；"):
                    k, _, v = kv.partition(" = ")
                    if k:
                        cur.params[k] = v
                continue
            if ln.startswith("- 圖："):
                v = ln[len("- 圖："):].strip()
                if v.startswith("![](") and v.endswith(")"):
                    v = v[4:-1]
                cur.figure = v
                continue
            if not ln.strip() and not body:
                meta_done = True
                continue
            meta_done = True
        body.append(ln)
    close()
    return entries


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return parse(f.read())
    except FileNotFoundError:
        return []


def save(path, entries, title=""):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(entries, title))
    os.replace(tmp, path)


def unique_time(entries, t=None):
    """同一秒加兩筆：往後推一秒（時間當作編號，不能重複）。"""
    t = t or now()
    used = {e.time for e in entries}
    base = time.mktime(time.strptime(t, "%Y-%m-%d %H:%M:%S"))
    while t in used:
        base += 1
        t = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(base))
    return t


def add(path, entry, title=""):
    """加一筆（讀最新的檔再寫回去：使用者用編輯器改過、AI 同時加的都不會被蓋掉）。"""
    with _LOCK:
        entries = load(path)
        entry.time = unique_time(entries, entry.time)
        entries.append(entry)
        save(path, entries, title)
    return entry


def remove(path, when, title=""):
    with _LOCK:
        entries = load(path)
        keep = [e for e in entries if e.time != when]
        gone = [e for e in entries if e.time == when]
        if gone:
            save(path, keep, title)
    return gone[0] if gone else None


def figure_name(page, when):
    return f"{FIG_DIR}/{when.replace(':', '').replace(' ', '_')}_{page}.png"
