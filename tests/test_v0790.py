"""v0.79.0：設定搬家（不帶金鑰）、複製診斷、結果索引的快取上限。只用合成的設定。"""
import json
import os

import pytest

from magic.core import portable
from magic.yeep_core import tmpfiles


def test_scrub_and_merge_keep_local_secrets():
    s = {"dpi": 300, "etching": {"gsheet_token": "T", "gsheet_script_url": "U", "gsheet_key": "K", "csv_path": "p",
                                 "service_account": "sa"},
         "samples": {"sheet": "URL", "sheet_token": "x", "root": "r", "sheet_sync": True}}
    out = portable.scrub(s)
    assert out["dpi"] == 300 and out["etching"]["csv_path"] == "p" and out["samples"]["root"] == "r"
    flat = json.dumps(out)
    for secret in ('"T"', '"U"', '"K"', '"sa"', '"URL"', '"x"'):
        assert secret not in flat
    local = {"dpi": 200, "etching": {"gsheet_token": "MINE", "csv_path": "old"}, "samples": {"sheet": "MYURL"}}
    m = portable.merge(local, out)
    assert m["dpi"] == 300 and m["etching"]["csv_path"] == "p"
    assert m["etching"]["gsheet_token"] == "MINE" and m["samples"]["sheet"] == "MYURL", "這台電腦的金鑰、網址不能被蓋掉"


def test_export_apply_roundtrip(monkeypatch):
    from magic.core import settings as S
    a, b = tmpfiles.mkdtemp("magic_v0790_"), tmpfiles.mkdtemp("magic_v0790_")
    try:
        from pathlib import Path
        monkeypatch.setattr(S, "data_dir", lambda: Path(a))
        store = {"s": {"dpi": 111, "etching": {"gsheet_token": "SECRET"}}, "g": {"pins": [1, 2], "flake_geo": "1x1+0+0"}}
        monkeypatch.setattr(S, "load_settings", lambda: store["s"])
        monkeypatch.setattr(S, "save_settings", lambda d: store.__setitem__("s", d))
        monkeypatch.setattr(S, "load_gui_state", lambda: store["g"])
        monkeypatch.setattr(S, "save_gui_state", lambda d: store.__setitem__("g", d))
        with open(os.path.join(a, "synonyms.json"), "w", encoding="utf-8") as f:
            json.dump({"輸出": ["匯出"]}, f, ensure_ascii=False)
        z = os.path.join(b, "pack.zip")
        names = portable.export(z, "0.79.0")
        assert "settings.json" in names and "synonyms.json" in names
        with open(z, "rb") as f:
            assert b"SECRET" not in f.read()
        import zipfile
        with zipfile.ZipFile(z) as zf:
            assert b"SECRET" not in zf.read("settings.json") and b"flake_geo" not in zf.read("gui_state.json")
        store["s"] = {"dpi": 5, "etching": {"gsheet_token": "LOCAL"}}
        store["g"] = {"flake_geo": "9x9+1+1"}
        os.remove(os.path.join(a, "synonyms.json"))
        done = portable.apply(z)
        assert set(done) == {"settings.json", "gui_state.json", "synonyms.json"}
        assert store["s"]["dpi"] == 111 and store["s"]["etching"]["gsheet_token"] == "LOCAL"
        assert store["g"] == {"pins": [1, 2], "flake_geo": "9x9+1+1"}
        assert os.path.isfile(os.path.join(a, "synonyms.json"))
        bad = os.path.join(b, "x.zip")
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("settings.json", "{}")
        with pytest.raises(ValueError):
            portable.apply(bad)
        with open(bad, "w", encoding="utf-8") as f:
            f.write("not a zip")
        with pytest.raises(ValueError):
            portable.read(bad)
    finally:
        tmpfiles.remove(a)
        tmpfiles.remove(b)


def test_results_index_cache_is_capped():
    from magic.fab import results_index as R
    assert 0 < R.MAX_CACHE <= 10000
    import inspect
    assert "MAX_CACHE" in inspect.getsource(R).split("_cache[path] =")[0][-200:]


def test_diag_text_has_version_and_no_paths():
    pytest.importorskip("tkinter")
    from magic import __version__
    from magic.gui import status_history as SH

    class Cur:
        key = "PPMS"
        current = None

    class App:
        current = Cur()
        status_log = SH.History()
    App.status_log.add("存好了", "ok")
    t = SH.diag_text(App())
    assert __version__ in t and "PPMS" in t and "存好了" in t
