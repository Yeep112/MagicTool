"""發佈前檢查（共用）：任何一項沒過就停下來、說明原因。publish / 收更新 在推到 main 之前呼叫。

做什麼
  check_email(email)              git 的 user.email 要是 GitHub 的 noreply 地址（不會把私人 email 公開在每一個 commit 上）
  check_docs(root)                CLAUDE.md、docs/ 要在（給 AI 和接手的人看的固定規則、架構）
  scan_files(root, files)         要發佈的檔案裡不能有：.db / .sqlite（量測資料庫）、token 格式的字串（GitHub token、
                                  Google 金鑰、私鑰、Telegram bot token、團隊設定碼）、寫死的 IP（127.x、文件範例用的
                                  192.0.2.x / 198.51.100.x / 203.0.113.x 除外）、Google Sheet 網址
  issues(root, files, email)      上面全部 → [給人看的問題…]（空的 = 都過了）

怎麼用
  bad = issues(root, 這次要發佈的檔案, git config user.email)；bad 不是空的就不要發佈，把每一行給使用者看。

依賴：只有標準函式庫。
"""
from __future__ import annotations

import os
import re

BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".icns", ".pdf", ".zip", ".gz", ".whl", ".pyc", ".ttf", ".otf",
              ".woff", ".woff2", ".mp4", ".mov", ".xlsx"}
DB_EXT = {".db", ".sqlite", ".sqlite3"}
TOKEN_PATTERNS = (
    ("GitHub token", r"\bghp_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{40,}|\bgh[ousr]_[A-Za-z0-9]{30,}"),
    ("Google 金鑰", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("私鑰", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("Telegram bot token", r"(?<![\d])\d{8,10}:[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])"),
    ("團隊設定碼", r"MAGIC-SHEET:[A-Za-z0-9+/=_-]{20,}"),
)
SHEET_URL = re.compile(r"docs\.google\.com/spreadsheets/d/[A-Za-z0-9_-]{20,}")
IP = re.compile(r"(?<![\d.])((?:\d{1,3}\.){3}\d{1,3})(?![\d.])")
IP_OK = ("127.", "0.0.0.0", "255.255.255.", "192.0.2.", "198.51.100.", "203.0.113.")
MAX_BYTES = 5 * 1024 * 1024


def check_email(email):
    e = (email or "").strip().lower()
    if not e:
        return ["git 還沒有設定 user.email（GitHub Desktop → File → Options → Git，選 noreply 的那一個）"]
    if not e.endswith("@users.noreply.github.com"):
        return [f"git 的 user.email 是 {email}：公開的 repo 會把它寫在每一個 commit 上。請改成 GitHub 的 noreply 地址"
                "（GitHub Desktop → File → Options → Git；或 GitHub 網站 Settings → Emails 看你的 …@users.noreply.github.com）"]
    return []


def check_docs(root):
    out = []
    if not os.path.isfile(os.path.join(root, "CLAUDE.md")):
        out.append("少了 CLAUDE.md（給 AI 看的固定規則）")
    if not os.path.isdir(os.path.join(root, "docs")):
        out.append("少了 docs/ 資料夾（架構、怎麼測試、怎麼發佈）")
    return out


def _ip_bad(ip):
    if ip.startswith(IP_OK):
        return False
    try:
        parts = [int(x) for x in ip.split(".")]
    except ValueError:
        return False
    return all(0 <= x <= 255 for x in parts)


def scan_text(text):
    """一段文字 → [(種類, 找到的字（遮掉中間）)]。"""
    hits = []
    for name, pat in TOKEN_PATTERNS:
        for m in re.finditer(pat, text):
            hits.append((name, _mask(m.group(0))))
    for m in SHEET_URL.finditer(text):
        hits.append(("Google Sheet 網址", _mask(m.group(0))))
    for m in IP.finditer(text):
        if _ip_bad(m.group(1)):
            hits.append(("寫死的 IP", m.group(1)))
    return hits


def _mask(s):
    return s if len(s) <= 12 else s[:8] + "…" + s[-3:]


def scan_files(root, files):
    out = []
    for rel in files:
        rel = str(rel).strip().strip('"')
        if not rel:
            continue
        ext = os.path.splitext(rel)[1].lower()
        if ext in DB_EXT:
            out.append(f"{rel}：資料庫檔（.db）不能放進公開的 repo")
            continue
        if ext in BINARY_EXT:
            continue
        p = os.path.join(root, rel)
        try:
            if not os.path.isfile(p) or os.path.getsize(p) > MAX_BYTES:
                continue
            with open(p, encoding="utf-8", errors="ignore") as f:
                text = f.read()
        except OSError:
            continue
        for kind, s in scan_text(text)[:3]:
            out.append(f"{rel}：有{kind}（{s}）")
    return out


def issues(root, files, email):
    return check_email(email) + check_docs(root) + scan_files(root, files)
