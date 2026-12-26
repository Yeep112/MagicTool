"""v0.113.0：是不是擁有者的電腦看發佈私鑰，不看 .git（使用者 2026-12-26）。金鑰都是測試臨時產生的，不讀這台電腦真的那一份。"""
import json
import os
from pathlib import Path

import pytest

from magic.ai import mcp, ownerkey, spec

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def key(tmp_path, monkeypatch):
    """一把臨時的金鑰，當成發佈金鑰。"""
    secret = os.urandom(32)
    f = tmp_path / "k.txt"
    f.write_text(f"# 測試用\n\n{secret.hex()}\n", encoding="utf-8")
    monkeypatch.setenv("LTA_SIGNING_KEY", str(f))
    monkeypatch.setattr(ownerkey, "PUBKEY", ownerkey.public_key(secret).hex())
    monkeypatch.setattr(ownerkey, "_SEEN", {})
    return f


def test_rfc8032_vectors():
    for sk, pk in (("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
                    "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"),
                   ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
                    "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c")):
        assert ownerkey.public_key(bytes.fromhex(sk)).hex() == pk


def test_the_real_key_makes_it_the_owners(key):
    assert spec.is_owner() is True
    assert mcp.Handler(caller=lambda n, a: {}).owner is True


@pytest.mark.parametrize("text", ["", "# 只有註解\n", "不是金鑰", "ab" * 31, "ab" * 32, "ab" * 5000])
def test_a_file_with_the_same_name_is_not_enough(key, text):
    key.write_text(text, encoding="utf-8")
    assert spec.is_owner() is False
    key.write_bytes(b"\xff\xfe\x00\x81")
    os.utime(key, (1, 1))
    assert spec.is_owner() is False


def test_no_key_means_look_only_even_in_a_git_clone(tmp_path, monkeypatch):
    from magic import updater
    monkeypatch.setenv("LTA_SIGNING_KEY", str(tmp_path / "nothing.txt"))
    monkeypatch.setattr(updater, "is_dev_folder", lambda root=None: True)         # 別人 clone 下來的
    assert spec.is_owner() is False
    assert spec.cap(spec.OPERATE, spec.is_owner()) == spec.READ                   # 設定檔寫「可以修改」也沒用
    names = {t["name"] for t in spec.mcp_tools(owner=spec.is_owner())}
    assert not names & {"set_params", "run_analysis", "add_note", "get_ci_results", "get_diagnostics"}
    called = []
    h = mcp.Handler(caller=lambda n, a: called.append(n) or {})
    assert h.owner is False


def test_taking_the_key_away_takes_effect_without_a_restart(key):
    assert spec.is_owner() is True
    key.unlink()
    assert spec.is_owner() is False


def test_it_looks_where_lowtempanalysis_keeps_it(tmp_path):
    f = ownerkey.key_file
    assert f({"LOCALAPPDATA": "L"}, "win32", "H") == os.path.join("L", "LowTempAnalysis", "release_signing_key.txt")
    assert f({}, "darwin", "H").startswith(os.path.join("H", "Library", "Application Support", "LowTempAnalysis"))
    assert f({}, "linux", "H").startswith(os.path.join("H", ".local", "share", "LowTempAnalysis"))


def test_the_key_never_leaves_the_module():
    src = (ROOT / "magic/ai/ownerkey.py").read_text(encoding="utf-8")
    for bad in ("print(", "logging", "urllib", "socket", "subprocess", ".write("):
        assert bad not in src, bad
    users = [p for p in (ROOT / "magic").rglob("*.py") if "ownerkey" in p.read_text(encoding="utf-8") and p.name != "ownerkey.py"]
    for p in users:
        for ln in p.read_text(encoding="utf-8").splitlines():
            assert "ownerkey." not in ln or "ownerkey.verified()" in ln or "ownerkey.py" in ln, (p.name, ln)


def test_nothing_shown_to_others_says_how_to_become_the_owner():
    cards = (ROOT / "magic/gui/help_cards.py").read_text(encoding="utf-8")
    card = cards[cards.index("AI_CARD = "):cards.index("NOTES_CARD = ")]
    text = spec.INSTRUCTIONS + card + json.dumps(spec.mcp_tools(owner=False), ensure_ascii=False)
    for bad in ("release_signing_key", "LTA_SIGNING_KEY", ".git", "開發資料夾", "私鑰"):
        assert bad not in text, bad


def test_the_pending_bar_asks_only_on_the_owners_computer():
    src = (ROOT / "magic/gui/app.py").read_text(encoding="utf-8")
    body = src[src.index("def check_pending"):src.index("def _on_pending_info")]
    assert body.index("spec.is_owner()") < body.index("updater.pending_info()")
