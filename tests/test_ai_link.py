"""AI 連線（MCP）：權限、協定、本機連線、接上 Claude Desktop 的設定檔、診斷資訊的遮罩。不需要開視窗。"""
import io
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from magic.ai import clients, devinfo, link, mcp, spec

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGIC_DATA", str(tmp_path))
    return tmp_path


# ---------------------------------------------------------------------------------------------- 權限（定案）
def test_permissions_owner_and_others():
    # 其他人的電腦：只能看，操作和擁有者的工具都不行（設定檔被改成「可以操作」也一樣）
    assert spec.cap(spec.OPERATE, owner=False) == spec.READ
    assert spec.cap(spec.ASK, owner=False) == spec.READ
    assert spec.levels_for(False) == (spec.OFF, spec.READ)
    assert spec.levels_for(True) == (spec.OFF, spec.READ, spec.ASK, spec.OPERATE)
    for t in ("get_state", "screenshot", "list_analyses", "get_data", "get_notes"):
        assert spec.allowed(t, spec.READ, owner=False)
        assert not spec.allowed(t, spec.OFF, owner=False)
    for t in ("set_params", "run_analysis", "export_result", "switch_page", "afm_measure", "get_ci_results",
              "get_diagnostics", "add_note"):
        assert not spec.allowed(t, spec.OPERATE, owner=False), t
    # 擁有者：只能看 → 看得到 CI、診斷；可以操作 → 都可以
    assert spec.allowed("get_ci_results", spec.READ, owner=True)
    assert spec.allowed("get_diagnostics", spec.READ, owner=True)
    assert not spec.allowed("set_params", spec.READ, owner=True)
    assert spec.allowed("set_params", spec.OPERATE, owner=True)
    assert spec.allowed("set_params", spec.ASK, owner=True)               # 每次先問我：可以修改，但先跳視窗問
    assert not spec.allowed("set_params", spec.ASK, owner=False)
    assert not spec.allowed("nope", spec.OPERATE, owner=True)
    names = {t["name"] for t in spec.mcp_tools(owner=False)}
    assert names == {"get_state", "screenshot", "list_analyses", "get_data", "get_notes", "flake_photos"}   # 筆記、照片清單：其他人只能看
    assert not spec.allowed("add_note", spec.READ, owner=True) and spec.allowed("add_note", spec.ASK, owner=True)
    assert len(spec.mcp_tools(owner=True)) == len(spec.TOOLS)
    for t in spec.mcp_tools(owner=True):
        assert t["inputSchema"]["type"] == "object" and t["description"]
    # 發佈更新不是 AI 的工具（只有你按收更新才會發生）
    assert not any("publish" in t["name"] or "release" in t["name"] for t in spec.TOOLS)


# ---------------------------------------------------------------------------------------------- MCP 協定
def _h(owner=True, caller=None):
    return mcp.Handler(caller=caller or (lambda name, args: {"text": f"{name} ok", "n": 1}), owner=owner)


def test_mcp_initialize_list_call():
    h = _h()
    r = h.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                  "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t"}}})
    assert r["result"]["protocolVersion"] == "2025-03-26"
    assert r["result"]["serverInfo"]["name"] == "magic-tool" and "tools" in r["result"]["capabilities"]
    assert "繁體中文" in r["result"]["instructions"]
    r = h.handle({"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}})
    assert r["result"]["protocolVersion"] == mcp.PROTOCOLS[0]
    assert h.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert h.handle({"jsonrpc": "2.0", "id": 3, "method": "ping"})["result"] == {}
    tools = h.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})["result"]["tools"]
    assert any(t["name"] == "screenshot" for t in tools)
    r = h.handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                  "params": {"name": "get_state", "arguments": {}}})["result"]
    assert not r["isError"] and r["content"][0] == {"type": "text", "text": "get_state ok"}
    assert json.loads(r["content"][1]["text"]) == {"n": 1}
    r = h.handle({"jsonrpc": "2.0", "id": 6, "method": "nope"})
    assert r["error"]["code"] == -32601


def test_mcp_images_errors_and_others_cannot_operate():
    img = {"text": "圖", "images": [{"data": "QUJD", "mimeType": "image/png"}]}
    h = _h(caller=lambda name, args: img)
    c = h.call_tool("screenshot", {})["content"]
    assert c[0]["text"] == "圖" and c[1] == {"type": "image", "data": "QUJD", "mimeType": "image/png"}

    def down(name, args):
        raise link.NotRunning("Magic Tool 沒有開")
    r = _h(caller=down).call_tool("get_state", {})
    assert r["isError"] and "⚙ 設定 → AI 連線" in r["content"][0]["text"]

    def denied(name, args):
        raise RuntimeError("這個動作需要「可以操作」")
    r = _h(caller=denied).call_tool("set_params", {"params": {"x": 1}})
    assert r["isError"] and "可以操作" in r["content"][0]["text"]
    calls = []
    other = _h(owner=False, caller=lambda n, a: calls.append(n))
    for t in ("set_params", "get_ci_results"):
        assert other.call_tool(t, {})["isError"]
    assert calls == [], "其他人的電腦：只有擁有者能用的工具連送都不送"
    assert _h().call_tool("no_such_tool", {})["isError"]


def test_mcp_serve_lines():
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"jsonrpc": "2.0", "method": "notifications/initialized"}]
    raw = b"\n".join(json.dumps(m).encode() for m in msgs) + b"\nnot json\n\n"
    out = io.BytesIO()
    mcp.serve(io.BytesIO(raw), out, _h())
    lines = out.getvalue().decode("utf-8").splitlines()
    assert len(lines) == 2                                        # 通知沒有回覆
    assert json.loads(lines[0])["result"] == {} and json.loads(lines[1])["error"]["code"] == -32700


# ---------------------------------------------------------------------------------------------- 本機連線
def test_server_token_and_stop(data_dir):
    seen = []

    def handle(tool, args):
        seen.append((tool, args))
        if tool == "boom":
            raise PermissionError("權限不夠")
        return {"text": "好", "args": args}
    srv = link.Server(handle, "read").start()
    try:
        d = link.read_conn()
        assert d["port"] == srv.port and d["level"] == "read" and len(d["token"]) >= 32
        if os.name != "nt":
            assert (os.stat(link.conn_path()).st_mode & 0o077) == 0, "連線資訊只有自己看得到"
        assert link.call("get_state", {"a": 1}) == {"text": "好", "args": {"a": 1}}
        with pytest.raises(RuntimeError, match="權限不夠"):
            link.call("boom")
        with pytest.raises(RuntimeError, match="token"):
            link.call("get_state", conn=dict(d, token="wrong"))
        s = socket.create_connection(("127.0.0.1", srv.port), timeout=3)      # 瀏覽器的網頁送 HTTP：不理
        s.sendall(b"POST / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n{}\n")
        rep = json.loads(s.recv(4096).decode().splitlines()[0])
        s.close()
        assert not rep["ok"] and len(seen) == 2
        srv.set_level("operate")
        assert link.read_conn()["level"] == "operate"
    finally:
        srv.stop()
    assert link.read_conn() is None, "關掉時要刪掉連線資訊"
    with pytest.raises(link.NotRunning):
        link.call("get_state")


def test_mcp_subprocess_end_to_end(data_dir):
    """AI 程式實際啟動 python -m magic mcp → 轉給 Magic Tool（這裡用假的） → 回覆。stdout 只有協定訊息。"""
    srv = link.Server(lambda tool, args: {"text": f"頁面：PPMS（{tool}）"}, "read").start()
    try:
        env = dict(os.environ, MAGIC_DATA=str(data_dir), PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8")
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_state", "arguments": {}}}]
        inp = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in msgs).encode("utf-8")
        p = subprocess.run([sys.executable, "-m", "magic", "mcp"], input=inp, capture_output=True, env=env,
                           cwd=str(data_dir), timeout=60)
    finally:
        srv.stop()
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")
    lines = [json.loads(x) for x in p.stdout.decode("utf-8").splitlines()]
    assert [x["id"] for x in lines] == [1, 2, 3]
    assert lines[2]["result"]["content"][0]["text"] == "頁面：PPMS（get_state）"


# ---------------------------------------------------------------------------------------------- 接上 Claude Desktop
def test_add_to_claude_desktop_config(tmp_path):
    cfg = tmp_path / "Claude" / "claude_desktop_config.json"
    ok, msg = clients.add_to_config(cfg)                       # 沒有設定檔：新建
    assert ok and json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"]["magic-tool"]["args"] == ["-m", "magic", "mcp"]
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}), encoding="utf-8")
    ok, _ = clients.add_to_config(cfg)
    d = json.loads(cfg.read_text(encoding="utf-8"))
    assert ok and d["theme"] == "dark" and set(d["mcpServers"]) == {"other", "magic-tool"}, "原本的設定要留著"
    assert (cfg.parent / "claude_desktop_config.json.magictool.bak").exists()
    e = d["mcpServers"]["magic-tool"]
    assert Path(e["env"]["PYTHONPATH"]).resolve() == ROOT and not e["command"].lower().endswith("pythonw.exe")
    cfg.write_text("{ 壞掉的", encoding="utf-8")
    ok, msg = clients.add_to_config(cfg)
    assert not ok and cfg.read_text(encoding="utf-8") == "{ 壞掉的", "看不懂的設定檔不要動"
    # 寫完再讀一次確認（v0.64.0）：被同時蓋掉（例如 Claude Desktop 開著把舊的存回去）→ 說沒加成
    cfg.write_text("{}", encoding="utf-8")
    from unittest import mock
    from magic.yeep_core import mcpconfig as MC
    with mock.patch.object(MC, "has_server", return_value=False):
        ok, msg = clients.add_to_config(cfg)
    assert not ok and "再讀一次" in msg
    assert "claude mcp add magic-tool" in clients.claude_code_command()
    assert json.loads(clients.desktop_snippet())["mcpServers"]["magic-tool"]["command"]


# ---------------------------------------------------------------------------------------------- 擁有者的開發資訊
def test_devinfo_redact_and_ci(data_dir):
    t = devinfo.redact("url https://script.google.com/macros/s/AKfy/exec token=abc123 ghp_" + "a" * 30 +
                       " https://docs.google.com/spreadsheets/d/XYZ/edit")
    assert "AKfy" not in t and "abc123" not in t and "ghp_aaaa" not in t and "XYZ" not in t
    sha = "a" * 40

    def fake(url):
        if url.endswith("/compare/main...pending"):
            return {"ahead_by": 1, "status": "ahead", "commits": [{"sha": sha}]}
        if "raw.githubusercontent.com" in url:
            return {"version": "9.9.9", "notes": ["新功能"]}
        if "/check-runs?" in url:
            return {"check_runs": [{"id": 7, "name": "Windows", "status": "completed", "conclusion": "failure",
                                    "html_url": "u", "output": {"annotations_count": 1}}]}
        if url.endswith("/check-runs/7/annotations"):
            return [{"message": "自我測試沒過 token=SECRET"}]
        if "/pulls?head=" in url:
            return [{"number": 8, "html_url": "pr", "title": "v9.9.9"}]
        if "/reviews" in url or "/issues/8/comments" in url:
            return [{"body": "建議：這裡會切掉", "user": {"login": "bot"}, "submitted_at": "t"}]
        if "/pulls/8/comments" in url:
            return [{"body": "第 3 行 encoding", "user": {"login": "bot"}, "path": "a.py", "line": 3}]
        if "/commits/main" in url:
            return {"sha": sha, "commit": {"message": "v0"}}
        raise AssertionError(url)
    r = devinfo.ci_results(get_json=fake, repo="Yeep112/MagicTool")
    assert r["pending"]["version"] == "9.9.9" and r["pending_runs"][0]["conclusion"] == "failure"
    assert "SECRET" not in r["pending_runs"][0]["errors"][0]
    assert r["pr"]["number"] == 8 and any(c.get("where") == "a.py:3" for c in r["review"])
    assert r["main_runs"][0]["name"] == "Windows"
    logs = data_dir / "logs"
    logs.mkdir(exist_ok=True)
    (logs / "error.log").write_text("Traceback\nsheet_token = 123456\n", encoding="utf-8")
    d = devinfo.diagnostics()
    assert "Traceback" in d["error.log"] and "123456" not in d["error.log"] and "Magic Tool" in d["environment"]


def _line(port, msg):
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    with s:
        s.sendall(json.dumps(msg, ensure_ascii=False).encode("utf-8") + b"\n")
        buf = b""
        while b"\n" not in buf:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.split(b"\n")[0].decode("utf-8"))


def test_yeephub_list_and_content(data_dir):
    """v0.75.0：Yeep Hub 的 AI 連線問清單（op=list）、要 MCP 的 content（content=true）。"""
    seen = []

    def handle(tool, args):
        seen.append(tool)
        return {"text": "畫面", "page": "PPMS"}
    tools = spec.mcp_tools(owner=False)
    srv = link.Server(handle, "read", list_tools=lambda: tools).start()
    try:
        tok = link.read_conn()["token"]
        rep = _line(srv.port, {"token": tok, "op": "list"})
        assert rep["ok"] and [t["name"] for t in rep["result"]] == [t["name"] for t in tools]
        assert any(t["annotations"]["readOnlyHint"] for t in rep["result"])
        assert seen == [] and srv.n_calls == 0, "問清單不算一次呼叫"
        rep = _line(srv.port, {"token": tok, "op": "call", "tool": "get_state", "args": {}, "content": True})
        assert rep["ok"] and rep["result"][0] == {"type": "text", "text": "畫面"}
        assert _line(srv.port, {"token": "bad", "op": "list"})["ok"] is False
    finally:
        srv.stop()
