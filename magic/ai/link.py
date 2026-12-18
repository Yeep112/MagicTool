"""Magic Tool（介面）和 MCP 那一端之間的連線：只在本機（127.0.0.1），每次打開產生新的 token。

協定很簡單：連上 → 送一行 JSON {"token", "tool", "args"} → 收一行 JSON {"ok", "result" | "error"} → 斷線。
Yeep Hub 的 AI 連線也用這個（v0.75.0）：{"token", "op": "list"} 回工具清單（MCP 格式，只列現在的權限能用的）；
呼叫時多帶 "content": true，result 直接是 MCP 的 content。Yeep Hub 只轉標了 readOnlyHint 的工具。
瀏覽器的網頁就算連到這個 port 也只能送 HTTP（第一行不是 JSON），而且不知道 token，所以會被拒絕。

連線資訊（port、token）存在使用者資料夾的 ai_link.json（Windows：%LOCALAPPDATA%\\MagicTool，只有你看得到），
關掉 AI 連線或關掉軟體時刪掉。
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import socket
import threading
import time

MAX_REQUEST = 1 << 20            # 一個要求最多 1 MB（參數而已，不會更大）
MAX_REPLY = 64 << 20             # 回覆（含截圖）最多 64 MB
CONNECT_TIMEOUT = 3.0


def conn_path():
    from ..core.settings import data_dir
    return data_dir() / "ai_link.json"


def write_conn(port, token, level):
    p = conn_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"port": int(port), "token": token, "level": level, "pid": os.getpid(), "time": time.time()}, f)
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def read_conn():
    try:
        with open(conn_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and d.get("port") and d.get("token") else None
    except (OSError, ValueError):
        return None


def remove_conn(token=None):
    """刪掉連線資訊（token 給了：只有還是這一組時才刪，不會刪到另一個 Magic Tool 剛寫的）。"""
    d = read_conn()
    if token is not None and d is not None and d.get("token") != token:
        return
    try:
        os.remove(conn_path())
    except OSError:
        pass


def _read_line(sock, limit):
    buf = bytearray()
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            break
        i = chunk.find(b"\n")
        if i >= 0:
            buf += chunk[:i]
            break
        buf += chunk
        if len(buf) > limit:
            raise ValueError("太大了")
    if len(buf) > limit:
        raise ValueError("太大了")
    return bytes(buf)


class NotRunning(Exception):
    """Magic Tool 沒有開、或 AI 連線沒有打開。"""


def call(tool, args=None, timeout=120.0, conn=None):
    """（MCP 那一端）送一個工具呼叫給 Magic Tool，回傳 result；失敗丟出 NotRunning / RuntimeError。"""
    d = conn or read_conn()
    if not d:
        raise NotRunning("Magic Tool 沒有開，或 AI 連線沒有打開（⚙ 設定 → AI 連線）")
    try:
        s = socket.create_connection(("127.0.0.1", int(d["port"])), timeout=CONNECT_TIMEOUT)
    except OSError:
        raise NotRunning("連不到 Magic Tool：軟體可能關掉了，或 AI 連線已經關閉（⚙ 設定 → AI 連線）") from None
    with s:
        s.settimeout(timeout)
        msg = json.dumps({"token": d["token"], "tool": tool, "args": args or {}}, ensure_ascii=False)
        s.sendall(msg.encode("utf-8") + b"\n")
        raw = _read_line(s, MAX_REPLY)
    if not raw:
        raise RuntimeError("Magic Tool 沒有回應（可能剛好關掉了）")
    rep = json.loads(raw.decode("utf-8"))
    if not rep.get("ok"):
        raise RuntimeError(rep.get("error") or "Magic Tool 回覆錯誤")
    return rep.get("result")


class Server:
    """（Magic Tool 這一端）在背景執行緒等連線；每個要求交給 handle(tool, args) → result（可以丟出例外）。

    handle 在連線的執行緒裡被呼叫，要碰 Tk 的部分由 handle 自己送回主執行緒（app.post）。
    """

    def __init__(self, handle, level="read", list_tools=None):
        self.handle = handle
        self.list_tools = list_tools      # Yeep Hub 問「有哪些工具」（v0.75.0）：回 MCP 格式的清單
        self.level = level
        self.token = secrets.token_hex(24)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(4)
        self._sock.settimeout(0.5)
        self.port = self._sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="magic-ai-link", daemon=True)
        self.n_calls = 0

    def start(self):
        self._thread.start()
        write_conn(self.port, self.token, self.level)
        return self

    def set_level(self, level):
        self.level = level
        write_conn(self.port, self.token, level)

    def stop(self):
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        remove_conn(self.token)

    @property
    def running(self):
        return not self._stop.is_set()

    def _loop(self):
        while not self._stop.is_set():
            try:
                c, addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if addr[0] != "127.0.0.1":                 # 只接受本機（bind 已經限制，這裡再確認一次）
                c.close()
                continue
            threading.Thread(target=self._serve, args=(c,), name="magic-ai-call", daemon=True).start()

    def _reply(self, c, obj):
        try:
            c.sendall(json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n")
        except OSError:
            pass

    def _serve(self, c):
        with c:
            c.settimeout(10.0)
            try:
                raw = _read_line(c, MAX_REQUEST)
                req = json.loads(raw.decode("utf-8"))
                if not isinstance(req, dict):
                    raise ValueError
            except (OSError, ValueError, UnicodeDecodeError):
                self._reply(c, {"ok": False, "error": "看不懂的要求"})
                return
            tok = str(req.get("token") or "")
            if not hmac.compare_digest(tok.encode("utf-8"), self.token.encode("utf-8")):
                self._reply(c, {"ok": False, "error": "token 不對（請重新開啟 AI 連線，或重新啟動 AI 程式）"})
                return
            if self._stop.is_set():
                self._reply(c, {"ok": False, "error": "AI 連線已經關閉"})
                return
            c.settimeout(None)
            self.n_calls += 1
            try:
                if req.get("op") == "list":          # Yeep Hub 的 AI 連線（v0.75.0）：只問清單，不算一次呼叫
                    self.n_calls -= 1
                    self._reply(c, {"ok": True, "result": list(self.list_tools() if self.list_tools else [])})
                    return
                res = self.handle(str(req.get("tool") or ""), req.get("args") or {})
                if req.get("content"):               # Yeep Hub 轉給 AI：直接回 MCP 的 content（文字、截圖）
                    from .mcp import to_content
                    res = to_content(res)
                self._reply(c, {"ok": True, "result": res})
            except Exception as e:                       # 工具的錯誤（權限不夠、參數不對…）照實回給 AI
                self._reply(c, {"ok": False, "error": str(e) or type(e).__name__})
