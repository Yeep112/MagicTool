"""測試防護（v0.82.0，yeep-core 1.13.0 testguard）：pytest 不能讀寫真的開發資料夾裡的收更新紀錄。"""
import os

import pytest

from magic.yeep_core import receivemark as RM
from magic.yeep_core import testguard as TG

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # 這個 repo 自己：不在暫存裡


def test_receive_marks_outside_temp_fail_loudly():
    for fn in (RM.path, RM._hub_mark_path):
        assert TG.original(fn) is not fn, "tests/conftest.py 要呼叫 testguard.guard_receivemark"
        with pytest.raises(AssertionError) as e:
            fn(ROOT)
        assert "tmp_path" in str(e.value)
    with pytest.raises(AssertionError):
        RM.read(ROOT)


def test_receive_marks_in_tmp_path_work(tmp_path):
    root = str(tmp_path / "dev")
    os.makedirs(os.path.join(root, ".git"))
    RM.start(root, "0.82.0", by="folder", pid=None)
    RM.finish(root, "published", "0.82.0")
    assert RM.read(root)["version"] == "0.82.0"


def test_shared_data_outside_temp_fails_and_tmp_works(tmp_path, monkeypatch):
    """yeep-core 1.14.0：identity.json、sample_tags.json、telegram.json 也只能在暫存裡。"""
    from magic.yeep_core import identity, sampletags, telegram
    for k in ("YEEP_DATA", "LOCALAPPDATA", telegram.ENV):
        monkeypatch.delenv(k, raising=False)
    for fn in (identity.path, sampletags.path, telegram.path):
        with pytest.raises(AssertionError) as e:
            fn()
        assert "YEEP_DATA" in str(e.value)
    monkeypatch.setenv("YEEP_DATA", str(tmp_path))
    sampletags.add("P038", ["測試"])
    assert sampletags.get("P038") == ["測試"]
    assert str(identity.path()).startswith(str(tmp_path))
