"""v0.118.0：⌕ 我想要… 也找得到樣品和檔案。只找畫面上已經列出來的，不掃硬碟、不讀檔、不另外記錄。"""
import os
import time
from types import SimpleNamespace as N

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def app(tmp_path):
    """假的 app：三個檔、兩顆樣品、一個最近看過的。"""
    now = time.time()
    fs = []
    for k, (name, kind) in enumerate([("901_RT_cooldown.dat", "PPMS"), ("901b_RH_2K.dat", "PPMS"), ("notes.txt", "?"), ("Hall_1901.dat", "PPMS")]):
        p = tmp_path / name
        p.write_text("x" * (k + 1) * 1000, encoding="utf-8")
        fs.append(dict(path=str(p), name=name, kind=kind, mtime=now - k * 86400, size=(k + 1) * 1000))
    old = tmp_path / "old"
    old.mkdir()
    (old / "901_Raman_0514.txt").write_text("x", encoding="utf-8")
    shown = {str(tmp_path / "901_Z_Height.tiff")}
    (tmp_path / "901_Z_Height.tiff").write_bytes(b"0")
    (tmp_path / "901_Phase.tiff").write_bytes(b"0")
    afm = N(files=[dict(path=str(tmp_path / n), name=n) for n in ("901_Z_Height.tiff", "901_Phase.tiff")], tree=N(exists=lambda p: p in shown))
    lib = N(samples=[dict(label="901", key="p/901", project="TaS2", has_folder=True), dict(label="1901", key="p/1901", project="", has_folder=True)])
    pages = {"PPMS": N(data=N(files=fs)), "AFM": afm, "Samples": N(lib=lib)}
    return N(pages=pages, state={"recent_work": [{"path": str(old / "901_Raman_0514.txt"), "key": "Raman", "analysis": "光譜檢視"},
                                                 {"path": str(old / "901_gone.txt"), "key": "Raman"}, "亂的", {"path": None, "key": "PPMS"}]})


def _names(es):
    return [e[0] for e in es]


def test_a_sample_number_finds_the_sample_and_its_files(app):
    from magic.gui import datafind as DF
    es = DF.search(app, "901")
    assert _names(es)[0] == "樣品 901", "完全一樣的編號排第一"
    assert set(_names(es)) == {"樣品 901", "樣品 1901", "901_RT_cooldown.dat", "901b_RH_2K.dat", "Hall_1901.dat", "901_Raman_0514.txt", "901_Z_Height.tiff"}
    files = [e for e in es if e[4][0] == "file"]
    assert _names(files)[-1] == "Hall_1901.dat", "編號只是別的數字的一部分：排後面"
    assert all(len(e) == 5 and e[4][0] in DF.KINDS for e in es), "和功能清單的項目同一種格式"
    r = next(e for e in es if "Raman" in e[0])
    assert r[1] == r[3] == "Raman" and "上次用「光譜檢視」看" in r[2]


def test_all_the_words_must_match(app):
    from magic.gui import datafind as DF
    assert _names(DF.search(app, "901 rh")) == ["901b_RH_2K.dat"]
    assert DF.search(app, "901 nothing") == [] == DF.search(app, "") == DF.search(app, "9") == DF.search(app, None)
    assert "notes.txt" not in _names(DF.search(app, "notes")), "認不出來的檔打不開，不列"
    assert len(DF.search(app, "901", most=3)) == 3


def test_what_is_typed_decides_what_comes_first():
    from magic.gui import datafind as DF
    for q in ("901", "RT_cool", "x.dat", "S12"):
        assert DF.looks_like_data(q), q
    for q in ("厚度", "Tc", "hall", "", None):
        assert not DF.looks_like_data(q), q
    e = ("R–H：磁阻與 Hall", "PPMS", "磁阻 MR、Hall 載子濃度", "PPMS", ("analysis", "R–H"))
    assert DF.literal(e, "hall ppms") and not DF.literal(e, "xhall")


def test_no_page_built_yet_is_fine():
    """剛開軟體、頁面還沒建好、樣品還沒掃完：找不到就是空的，不能出錯。"""
    from magic.gui import datafind as DF
    assert DF.search(N(pages={}, state={}), "901") == []
    assert DF.search(N(pages={"Samples": N(lib=None), "PPMS": N(data=N(files=None)), "AFM": N()}, state={"recent_work": None}), "901") == []


def test_typed_names_are_not_logged(monkeypatch):
    """「找不到的字」是拿來補功能的同義字的：樣品編號、檔名是資料，不記。"""
    from magic.gui import featuremap as FM
    seen = []
    monkeypatch.setattr(FM, "misses", lambda app: N(add=seen.append))
    monkeypatch.setattr(FM, "counts", lambda app: {})
    monkeypatch.setattr(FM, "synonyms", lambda app: {})
    idx = [("存圖", "PPMS", "把圖存下來", "PPMS", ("button", "⇩ 存圖"))]
    a = N()
    FM.search(a, idx, "S901_RT", log=False)
    assert seen == []
    FM.search(a, idx, "S901_RT", guess=False)
    assert seen == [] and a._finder_nearest is False
    FM.search(a, idx, "完全沒有這個功能")
    assert seen == ["完全沒有這個功能"]


def test_it_stays_on_this_computer():
    with open(os.path.join(ROOT, "magic/gui/datafind.py"), encoding="utf-8") as fh:
        s = fh.read()
    for bad in ("open(", ".save(", "os.walk", "scandir", "listdir", "glob", "urllib", "socket", "subprocess", ".state["):
        assert bad not in s, bad
    with open(os.path.join(ROOT, "magic/gui/list_thumbs.py"), encoding="utf-8") as fh:
        c = fh.read()
    c = c[c.index("def cover("):c.index("class ListThumbs")]
    assert "datafind.cover(" in c, "AI 的截圖要把找到資料的視窗塗掉"
    for p in ("magic/ai/spec.py", "magic/gui/ai_link.py"):
        with open(os.path.join(ROOT, p), encoding="utf-8") as fh:
            assert "datafind" not in fh.read(), p


# ---------------------------------------------------------------------- 樣品：點了一步，看得到這一步改了剖面的哪裡
def _record():
    return {"type": "hBN/graphene/hBN", "steps": [
        {"id": "a", "kind": "transfer", "params": {"layers": [["hBN", 30], ["graphene", 1], ["hBN", 20]]}},
        {"id": "b", "kind": "afm"},
        {"id": "c", "kind": "contact", "n": 1, "substeps": [{"kind": "rie", "params": {"hbn_nm": 20, "oe_nm": 5}},
                                                            {"kind": "deposit", "params": {"layers": [["Cr", 5], ["Au", 60]]}}]},
        {"id": "d", "kind": "ion_mill"}]}


def test_what_a_step_did_to_the_cross_section():
    from magic.gui import stepart as SA
    r = _record()
    got = [([m for m, _c in SA.change(r, i)["added"]], SA.change(r, i)["removed"]) for i in range(4)]
    assert got == [(["hBN", "graphene"], False), ([], False), (["Au", "Cr"], True), ([], True)]
    c = SA.change(r, 3)
    gone = SA._gone(SA._columns(c["before"]), SA._columns(c["after"]))
    assert gone and all(t > y for _a, _b, t, y in gone)
    assert min(a for a, _b, _t, _y in gone) >= 2.0 - 0.06 and max(b for _a, b, _t, _y in gone) <= 8.0 + 0.06, "只有蝕刻到的範圍"
    assert SA.change({"steps": [{"kind": "??"}]}, 0)["added"] == [], "看不懂的步驟不能出錯"


def test_new_layers_are_bright_and_old_ones_faded():
    from magic.fab.visual import color_of
    from magic.gui import stepart as SA
    from magic.gui.colors import to_rgb
    r, ink = _record(), "#231d38"

    def near(im, c, n=30):
        px = im.load()
        return any(max(abs(p - q) for p, q in zip(px[x, y], c)) <= n for x in range(0, im.width, 3) for y in range(0, im.height, 3))
    hbn, gold, red = to_rgb(color_of("hBN")), to_rgb(color_of("Au")), to_rgb("#ff8f7d")
    ims = [SA.step_image(SA.change(r, i), i, 300, 100, ink) for i in range(4)]
    assert all(im.size == (300, 100) and im.mode == "RGB" for im in ims), "圖要是不透明的"
    assert near(ims[0], hbn) and near(ims[1], hbn), "剛疊上去的、沒有改變的步驟：照原本的顏色"
    assert near(ims[2], gold) and not near(ims[2], hbn, 20), "這一步加的亮、以前的淡"
    im = ims[3].convert("RGB")
    assert sum(1 for x in range(im.width) for y in range(im.height) if max(abs(p - q) for p, q in zip(im.getpixel((x, y)), red)) < 60) > 20, "只蝕刻一兩 nm 也看得到"
