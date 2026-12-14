"""接上 AI 程式：Claude Desktop 的設定檔、Claude Code 的指令（不 import tkinter，測試、命令列都能用）。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from ..core import settings as S
from .spec import SERVER_NAME


def python_for_mcp():
    """AI 程式要用有主控台的 python.exe 啟動（pythonw.exe 沒有 stdin / stdout）。"""
    p = Path(sys.executable)
    if p.name.lower() == "pythonw.exe" and p.with_name("python.exe").exists():
        return str(p.with_name("python.exe"))
    return str(p)


def mcp_entry():
    return {"command": python_for_mcp(), "args": ["-m", "magic", "mcp"],
            "env": {"PYTHONPATH": str(S.TOOL_ROOT), "PYTHONIOENCODING": "utf-8"}}


def desktop_snippet():
    return json.dumps({"mcpServers": {SERVER_NAME: mcp_entry()}}, ensure_ascii=False, indent=2)


def claude_code_command():
    e = mcp_entry()
    return (f'claude mcp add {SERVER_NAME} -e PYTHONPATH="{e["env"]["PYTHONPATH"]}" -e PYTHONIOENCODING=utf-8 '
            f'-- "{e["command"]}" -m magic mcp')


def desktop_config_paths():
    """Claude Desktop 的設定檔。Windows 的 Claude Desktop（MSIX 安裝）其實讀 Packages 底下的那一份，兩個都寫。"""
    out = []
    if sys.platform.startswith("win"):
        loc = os.environ.get("LOCALAPPDATA")
        if loc:
            for pkg in sorted(Path(loc, "Packages").glob("Claude_*")):
                out.append(pkg / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json")
        if os.environ.get("APPDATA"):
            out.append(Path(os.environ["APPDATA"]) / "Claude" / "claude_desktop_config.json")
    elif sys.platform == "darwin":
        out.append(Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json")
    else:
        out.append(Path.home() / ".config" / "Claude" / "claude_desktop_config.json")
    return out


def add_to_config(path):
    """把 magic-tool 加進一個 Claude Desktop 設定檔（原本的其他設定都留著，先備份）。回傳 (成功, 說明)。"""
    path = Path(path)
    data = {}
    if path.exists():
        text = path.read_text(encoding="utf-8")
        try:
            data = json.loads(text) if text.strip() else {}
        except ValueError:
            return False, f"{path}：格式不對，沒有改它（請自己貼上「☰ 複製設定」的內容）"
        if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
            return False, f"{path}：格式和預期的不一樣，沒有改它"
        path.with_name(path.name + ".magictool.bak").write_text(text, encoding="utf-8")
    data.setdefault("mcpServers", {})[SERVER_NAME] = mcp_entry()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    # 寫完再讀一次確認（v0.64.0，yeep-core 1.4.0 mcpconfig）：Claude Desktop 開著時會把整份設定存回去，可能同時蓋掉
    from ..yeep_core import mcpconfig as MC
    if not MC.has_server(SERVER_NAME, mcp_entry(), str(path)):
        return False, f"{path}：寫進去之後再讀一次，裡面沒有 {SERVER_NAME}（可能被 Claude Desktop 同時蓋掉，請先結束它再加一次）"
    return True, str(path)


def add_to_desktop(paths=None):
    paths = list(paths or desktop_config_paths())
    res = [add_to_config(p) for p in paths]
    return any(ok for ok, _ in res), res
