"""v0.63：和 LowTempAnalysis 共用的 yeep_core/netstate.py（離線模式開關、分辨沒網路）、收更新先看網路。不連網路。"""
import json
import os
import socket
import sys
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from magic import updater as U  # noqa: E402
from magic.yeep_core import netstate as NS  # noqa: E402


def test_shared_offline_switch(tmp_path, monkeypatch):
    p = tmp_path / "Yeep" / "network.json"
    monkeypatch.setenv("YEEP_NETWORK", str(p))
    assert NS.mode_path() == str(p) and not NS.offline_mode()
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"note": "別的軟體的"}), encoding="utf-8")
    assert NS.set_offline_mode(True) and NS.offline_mode()
    assert json.loads(p.read_text(encoding="utf-8")) == {"note": "別的軟體的", "offline": True}, "其他欄位不能動"
    assert NS.set_offline_mode(False) and not NS.offline_mode()
    assert NS.state_text(None, mode=True, queued=3) == "離線模式・3 筆待同步"


def test_offline_errors_recognised():
    assert NS.is_offline_error(urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed")))
    assert NS.is_offline_error(ConnectionError("x")) and NS.is_offline_error(TimeoutError())
    assert NS.is_offline_error(RuntimeError("HTTPSConnectionPool: Max retries exceeded"))
    assert not NS.is_offline_error(urllib.error.HTTPError("u", 403, "rate", None, None))
    assert not NS.is_offline_error(RuntimeError("找不到那一列"))


def test_receive_checks_network_first():
    assert U.net_ok("C:/local/origin.git", probe=lambda **k: False), "本機的 repo（測試）不用看網路"
    assert not U.net_ok("https://github.com/Yeep112/MagicTool.git", probe=lambda **k: False)
    assert U.net_ok("https://github.com/Yeep112/MagicTool.git", probe=lambda **k: True)
