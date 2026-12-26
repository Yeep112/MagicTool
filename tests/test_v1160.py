"""v0.116.0：快速預覽、首頁「接著上次」的圖、樣品「怎麼長出來的」、圖表樣式的小圖、符號都換成同一套圖示、mapping 檔認得出來。"""
import ast
import glob
import os
import unicodedata

import matplotlib
import numpy as np
import pytest

matplotlib.use("Agg")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    from magic.testdata import write_all
    d = tmp_path_factory.mktemp("demo")
    write_all(str(d))
    return d


class _App:
    """快速預覽只問 app 有哪些頁面（AFM 的色盤）。"""
    pages: dict = {}


# ------------------------------------------------------------------------------------------ mapping 檔
def test_mapping_files_are_recognised(demo, tmp_path):
    """mapping 的第一行是全部的波數，常常超過 8 KB：以前只讀開頭 8 KB 就說認不出來（清單上是灰色的「?」，「幫我看」說看不懂）。"""
    from magic.readers import detect, load
    f = demo / "Raman" / "synthetic_map_graphene.txt"
    assert os.path.getsize(f) > 8192 and detect(str(f)) == "Raman"
    ds = load(str(f))
    assert "map" in ds.header
    for name in sorted(os.listdir(demo / "Raman")):
        assert detect(str(demo / "Raman" / name)) == "Raman", name
    # 只是一長串數字、不是 mapping 的檔：照舊認不出來，不要亂猜
    odd = tmp_path / "numbers.txt"
    odd.write_text(" ".join(str(k) for k in range(4000)) + "\nhello\n", encoding="utf-8")
    assert detect(str(odd)) == "?"
    empty = tmp_path / "empty.txt"
    empty.write_text("", encoding="utf-8")
    assert detect(str(empty)) == "?"


# ------------------------------------------------------------------------------------------ 快速預覽
def test_quicklook_says_what_the_file_is(demo):
    from magic.gui import quicklook as QL
    im, lines = QL.look_at(_App, "PPMS", str(demo / "PPMS" / "synthetic_300K_2K_300K.dat"), 320, 160)
    assert im.size == (320, 160) and im.mode == "RGB"
    assert "7.2 K" in lines[0] and lines[1].startswith("1.994–300 K") and "點" in lines[1]
    im, lines = QL.look_at(_App, "Raman", str(demo / "Raman" / "synthetic_map_graphene.txt"), 320, 160)
    assert im is not None and any("384 條光譜" in s for s in lines)
    im, lines = QL.look_at(_App, "Raman", str(demo / "Raman" / "synthetic_monolayer.txt"), 320, 160)
    assert "條光譜" not in " ".join(lines) and "cm⁻¹" in " ".join(lines)


def test_quicklook_shows_the_whole_afm_image(tmp_path):
    """預覽看得到整張（照掃描範圍的比例），清單的小圖才裁成一樣大。"""
    from magic.gui import quicklook as QL
    from magic.testdata import afm_flake
    f = afm_flake(str(tmp_path / "afm"))
    im, lines = QL.look_at(_App, "AFM", str(f), 336, 168, whole=True)
    assert im.size[0] == im.size[1] > 168 and "µm" in lines[0]
    assert QL.look_at(_App, "AFM", str(f), 336, 168)[0].size == (336, 168)


def test_quicklook_does_not_read_huge_or_missing_files(demo, tmp_path, monkeypatch):
    from magic import readers as RD
    from magic.gui import quicklook as QL
    big = tmp_path / "big.dat"
    big.write_bytes(b"0" * 5000)
    monkeypatch.setattr(QL, "BIG", 1000)
    monkeypatch.setattr(QL, "look_at", lambda *a, **k: pytest.fail("不應該去讀"))
    assert not QL.loaded(str(big))
    im, lines = QL.get(_App, "PPMS", str(big), 10, 10)
    assert im is None and "打開" in lines[0]
    assert QL.get(_App, "PPMS", str(tmp_path / "沒有這個檔.dat"), 10, 10)[0] is None
    assert len(RD._CACHE) >= 0


def test_a_broken_file_does_not_raise(tmp_path):
    from magic.gui import quicklook as QL
    bad = tmp_path / "bad.dat"
    bad.write_text("[Header]\n這不是資料", encoding="utf-8")
    im, lines = QL.get(_App, "PPMS", str(bad), 40, 20)
    assert im is None and lines


# ------------------------------------------------------------------------------------------ 樣品怎麼長出來的
def test_stages_follow_the_record():
    from magic.gui import stepart as SA
    rec = {"type": "hBN/graphene/hBN", "steps": [{"id": "a", "kind": "design"}, {"id": "b", "kind": "transfer"}, {"id": "c", "kind": "clean"},
                                                 {"id": "d", "kind": "contact"}, {"id": "e", "kind": "afm"}]}
    st = SA.stages(rec)
    assert [s[1]["id"] for s in st] == ["b", "d"], "設計、清潔、AFM 看起來沒變，不算一個階段"
    assert st[-1][2].rects() == SA.build(rec).rects(), "最後一個階段 = 現在的樣子"
    assert SA.stages({}) == [] == SA.stages(None) == SA.stages({"steps": []})


def test_pick_keeps_the_first_and_the_last():
    from magic.gui.stepart import pick
    for n in (2, 3, 4, 7):
        got = pick(list(range(9)), n)
        assert len(got) == n and got[0] == 0 and got[-1] == 8 and got == sorted(set(got))
    assert pick([1, 2], 5) == [1, 2] and pick([1, 2, 3], 1) == [3]


# ------------------------------------------------------------------------------------------ 圖表樣式的小圖
def test_each_look_has_a_different_picture():
    from magic.core.figlook import LOOKS
    from magic.gui import look_picker as LP
    ims = {k: np.asarray(LP.mini(k, 50, 32, "#0a7ea4", "#dddddd", "#f7f6fa", False)).astype(int) for k in LOOKS}
    assert set(LP.TIPS) == set(LOOKS)
    for a in LOOKS:
        assert ims[a].shape == (32, 50, 3)
        for b in LOOKS:
            assert a == b or np.abs(ims[a] - ims[b]).sum() > 2000, (a, b)


# ------------------------------------------------------------------------------------------ 符號 → 圖示
ALLOWED = set("▾▸▴▼▲λμΔσ")             # 展開 / 收起的三角形、希臘字母


def test_no_button_shows_a_raw_symbol():
    """按鈕上的符號字在每台電腦的字型都不一樣（有的還是方塊）：每一個都要有自己畫的圖示。"""
    from magic.gui import icons as I
    bad = set()
    for p in glob.glob(os.path.join(ROOT, "magic", "gui", "*.py")):
        with open(p, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("Button", "Menubutton")):
                continue
            for k in n.keywords:
                texts = [c.value for c in ast.walk(k.value) if isinstance(c, ast.Constant) and isinstance(c.value, str)] if k.arg == "text" else []
                for s in texts:
                    c = s[:1]
                    if c and unicodedata.category(c) in ("So", "Sm", "Sk") and s[1:2] in ("", " ") and c not in ALLOWED and not I.split(s)[0]:
                        bad.add((os.path.basename(p), s))
    assert not bad, f"這些按鈕最前面的符號還沒有圖示（icons.GLYPH）：{sorted(bad)}"


def test_new_icons_are_drawn_and_readable_when_small():
    from magic.gui import icons as I
    for name in set(I.GLYPH.values()):
        for s in (14, 21):
            m = np.asarray(I.mask(name, s))
            assert m.shape == (s, s) and (m > 90).sum() >= 0.04 * s * s, f"{name}（{s} px）太淡，看不到"


# ------------------------------------------------------------------------------------------ 規矩
def test_new_pictures_stay_in_memory():
    """預覽、首頁的圖是使用者的資料畫出來的：只在記憶體，不寫到硬碟、不連網、不進 AI 工具；AI 的截圖會塗掉。"""
    for p in ("magic/gui/quicklook.py", "magic/gui/welcome.py", "magic/gui/look_picker.py", "magic/gui/finder.py"):
        with open(os.path.join(ROOT, p), encoding="utf-8") as fh:
            s = fh.read()
        for bad in (".save(", "urllib", "socket", "subprocess", "savefig") + (("open(",) if "quicklook" in p or "look_picker" in p else ()):
            assert bad not in s, (p, bad)
    with open(os.path.join(ROOT, "magic/ai/spec.py"), encoding="utf-8") as fh:
        assert "quicklook" not in fh.read()
    with open(os.path.join(ROOT, "magic/gui/list_thumbs.py"), encoding="utf-8") as fh:
        s = fh.read()
    cover = s[s.index("def cover("):s.index("class ListThumbs")]
    assert "quicklook.cover(" in cover and "home.cover(" in cover and "try" not in cover, "塗不掉就要丟例外，不能退回沒塗的那張"


def test_dark_theme_fields_are_not_white():
    """三點手動對位的輸入格以前寫死白底：深色外觀的字是淺色的，看不到。"""
    with open(os.path.join(ROOT, "magic/gui/point_table.py"), encoding="utf-8") as fh:
        assert 'fill="white"' not in fh.read()
