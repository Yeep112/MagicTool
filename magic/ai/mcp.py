"""MCP（Model Context Protocol）伺服器，stdio：由 AI 程式（Claude Desktop、Claude Code…）啟動：

    python -m magic mcp

一行一個 JSON-RPC 2.0 訊息（stdin 進、stdout 出；stdout 只能放協定訊息，其他的寫到 stderr）。
這個程式本身不碰你的資料：每個工具都轉給正在執行的 Magic Tool（magic/ai/link.py），
權限（關閉 / 只能看 / 可以操作）由 Magic Tool 那邊決定、記錄。
"""
from __future__ import annotations

import json
import sys

from . import link, spec

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")


def _version():
    try:
        from .. import __version__
        return __version__
    except Exception:
        return "0"


def _text(t):
    return {"type": "text", "text": str(t)}


def to_content(result):
    """Magic Tool 回來的結果 → MCP 的 content（文字、圖片）。"""
    out = []
    if isinstance(result, dict):
        imgs = result.get("images") or []
        text = result.get("text")
        rest = {k: v for k, v in result.items() if k not in ("images", "text")}
        if text:
            out.append(_text(text))
        if rest:
            out.append(_text(json.dumps(rest, ensure_ascii=False, indent=1)))
        for im in imgs:
            out.append({"type": "image", "data": im["data"], "mimeType": im.get("mimeType", "image/png")})
    else:
        out.append(_text(json.dumps(result, ensure_ascii=False) if not isinstance(result, str) else result))
    return out or [_text("（沒有內容）")]


class Handler:
    def __init__(self, caller=link.call, owner=None):
        self.caller = caller
        self.owner = spec.is_owner() if owner is None else bool(owner)

    def handle(self, msg):
        """一個 JSON-RPC 訊息 → 回覆（通知沒有回覆 → None）。"""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            if isinstance(msg, dict) and "id" in msg and "method" not in msg:
                return None                               # 對方回我們的（我們不送要求，忽略）
            return self._err(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")
        mid, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
        if "id" not in msg:                               # 通知（initialized、cancelled…）
            return None
        try:
            if method == "initialize":
                want = str(params.get("protocolVersion") or "")
                return self._ok(mid, {
                    "protocolVersion": want if want in PROTOCOLS else PROTOCOLS[0],
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": spec.SERVER_NAME, "title": "Magic Tool", "version": _version()},
                    "instructions": spec.INSTRUCTIONS,
                })
            if method == "ping":
                return self._ok(mid, {})
            if method == "tools/list":
                return self._ok(mid, {"tools": spec.mcp_tools(self.owner)})
            if method == "tools/call":
                return self._ok(mid, self.call_tool(params.get("name"), params.get("arguments") or {}))
            if method in ("resources/list", "prompts/list"):
                return self._ok(mid, {method.split("/")[0]: []})
            return self._err(mid, -32601, f"Method not found: {method}")
        except Exception as e:                             # 不要讓 AI 程式那邊整個斷線
            return self._err(mid, -32603, f"{type(e).__name__}: {e}")

    def call_tool(self, name, args):
        t = spec.BY_NAME.get(name)
        if t is None or (spec.owner_only(t) and not self.owner):
            return {"content": [_text(f"沒有這個工具：{name}（這台電腦的 AI 只能看、給建議）")], "isError": True}
        if not isinstance(args, dict):
            return {"content": [_text("arguments 要是物件")], "isError": True}
        try:
            res = self.caller(name, args)
        except link.NotRunning as e:
            return {"content": [_text(f"{e}。請使用者打開 Magic Tool，在 ⚙ 設定 → AI 連線 選「只能看」或「可以操作」。")],
                    "isError": True}
        except Exception as e:
            return {"content": [_text(str(e))], "isError": True}
        return {"content": to_content(res), "isError": False}

    @staticmethod
    def _ok(mid, result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    @staticmethod
    def _err(mid, code, message):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def serve(stdin=None, stdout=None, handler=None):
    """讀 stdin 每一行 → 回覆寫到 stdout（UTF-8，一行一個）。stdin 關掉就結束。"""
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    h = handler or Handler()
    for raw in stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            rep = Handler._err(None, -32700, "Parse error")
        else:
            if isinstance(msg, list):                      # 舊版的批次
                reps = [r for r in (h.handle(m) for m in msg) if r is not None]
                rep = reps or None
            else:
                rep = h.handle(msg)
        if rep is not None:
            stdout.write(json.dumps(rep, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
            stdout.flush()
    return 0


def main():
    try:
        return serve()
    except KeyboardInterrupt:
        return 0
