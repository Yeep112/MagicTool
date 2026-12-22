"""v0.85.0：收更新報告的電源資訊。"""
import os

from magic import selftest as ST


def test_power_info_parses_scheme_name(monkeypatch):
    if os.name != "nt":
        assert ST.power_info(lambda: b"x (Balanced)") == ""
        monkeypatch.setattr(os, "name", "nt")
    s = ST.power_info(lambda: "電源配置 GUID: 381b4222  (平衡)".encode("utf-8"))
    assert "電源計畫「平衡」" in s
    assert "電源計畫" not in ST.power_info(lambda: b"no parentheses here")

    def boom():
        raise OSError("powercfg 不見了")
    assert isinstance(ST.power_info(boom), str), "查不到不能讓測試出錯"
