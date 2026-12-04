"""v0.25.0：網頁簡報可以在瀏覽器裡自由編輯（拖曳、縮放、改字、加文字 / 圖片、加頁 / 刪頁 / 排順序、復原、存檔）。

結構的檢查每台都跑；真的開瀏覽器操作需要 playwright + Chromium（沒有就跳過）。測試資料是程式產生的。
"""
import copy
import json
import re

import pytest

from magic import testdata
from magic.fab import html_deck as HD
from magic.fab import records as R
from magic.fab import report_ppt as RP
from magic.fab import sheet as SH
from magic.fab import visual as V


@pytest.fixture(scope="module")
def deck_path(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("edit")
    p = testdata.write_samples(str(tmp / "demo"))
    lib = R.Library(str(tmp / "data"), "t", p["root"])
    lib.save_cache(SH.parse_table(SH.read_file(p["sheet"])), p["sheet"])
    lib.scan()
    s = next(x for x in lib.samples if x["label"] == "901")
    it = {"rec": copy.deepcopy(lib.preview(s)), "dir": s["dir"], "outlines": V.find_outlines(s["dir"])}
    path, n = RP.export([it], str(tmp / "deck.html"), "zh", fmt="html", theme="ppt")
    return path, n


def test_editor_is_in_every_deck(deck_path):
    doc = open(deck_path[0], encoding="utf-8").read()
    for want in ('id="edBar"', 'id="edSide"', 'id="edThumbs"', 'data-act="newSlide"', 'data-act="save"',
                 "showSaveFilePicker", "localStorage", "deckEditor", "Ctrl+Z", 'id="palette"'):
        assert want in doc, want
    pal = json.loads(re.search(r'<script id="palette" type="application/json">(.*?)</script>', doc).group(1))
    assert pal["a1"].upper() == HD.THEMES["ppt"]["c"]["a1"].upper() and all(v.startswith("#") for v in pal.values())
    assert 'data-fs="' in doc, "文字框要記住原本的字級（縮放、改字後重新縮到放得下）"
    assert 'preserveAspectRatio="none"' in doc, "線拉長時跟著框伸縮"
    # 列印 / 播放時看不到編輯的東西
    assert ".ed-bar,.ed-side,.ed-pop,.ed-help{display:none;}" in doc and "@media print{.ed-bar" in doc


def test_palette_only_solid_colours():
    for key in HD.THEMES:
        pal = HD.palette_colors(key)
        assert len(pal) >= 6 and all(re.fullmatch(r"#[0-9A-Fa-f]{6}", v) for v in pal.values()), key
        assert len({v.upper() for v in pal.values()}) == len(pal), key


def _browser():
    pw = pytest.importorskip("playwright.sync_api")
    try:
        p = pw.sync_playwright().start()
    except Exception as e:                      # pragma: no cover
        pytest.skip(f"playwright 不能用：{e}")
    try:
        b = p.chromium.launch()
    except Exception as e:                      # pragma: no cover
        p.stop()
        pytest.skip(f"沒有 Chromium：{e}")
    return p, b


def _title(pg):
    return pg.evaluate("(() => { const t = deck.slides[deck.cur].querySelector(':scope > .tx.title');"
                       " const r = t.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height,"
                       " left: t.style.left, top: t.style.top, text: t.textContent}; })()")


def test_edit_in_browser(deck_path, tmp_path):
    path, n = deck_path
    p, b = _browser()
    errs = []
    try:
        ctx = b.new_context(viewport={"width": 1280, "height": 720}, accept_downloads=True)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("file://" + path)
        pg.wait_for_timeout(400)
        pg.evaluate("localStorage.clear()")
        pg.reload()
        pg.wait_for_timeout(400)
        assert pg.evaluate("deck.slides.length") == n
        pg.keyboard.press("e")
        assert pg.evaluate("document.body.classList.contains('editing')")
        assert pg.evaluate("document.querySelectorAll('#edThumbs li').length") == n
        pg.keyboard.press("ArrowRight")                       # 沒選東西：方向鍵換頁
        assert pg.evaluate("deck.cur") == 1
        # 拖曳移動 → 復原 → 重做
        t = _title(pg)
        x, y = t["x"] + t["w"] / 2, t["y"] + t["h"] / 2
        pg.mouse.move(x, y)
        pg.mouse.down()
        pg.mouse.move(x + 60, y + 40, steps=6)
        pg.mouse.up()
        t2 = _title(pg)
        assert t2["left"] != t["left"] and pg.evaluate("deckEditor.state.sel.length") == 1
        pg.keyboard.press("Control+z")
        assert _title(pg)["left"] == t["left"]
        pg.keyboard.press("Control+y")
        assert _title(pg)["left"] == t2["left"]
        # 按兩下改字
        t = _title(pg)
        pg.mouse.dblclick(t["x"] + 20, t["y"] + t["h"] / 2)
        assert pg.evaluate("!!deckEditor.state.typing")
        pg.keyboard.press("End")
        pg.keyboard.type("（改過）")
        pg.keyboard.press("Escape")
        assert _title(pg)["text"].endswith("（改過）") and not pg.evaluate("!!deckEditor.state.typing")
        pg.wait_for_timeout(200)
        assert pg.evaluate("document.getElementById('edBar').offsetHeight") < 60, "1280 寬（1920 的 150%）工具列要一行放得下"
        # 拉右下角放大
        h = pg.evaluate("(() => { const r = document.querySelector('.ed-h[data-h=se]').getBoundingClientRect();"
                        " return [r.x + r.width / 2, r.y + r.height / 2]; })()")
        w0 = pg.evaluate("deckEditor.state.sel[0].style.width")
        pg.mouse.move(*h)
        pg.mouse.down()
        pg.mouse.move(h[0] - 80, h[1] + 30, steps=4)
        pg.mouse.up()
        assert pg.evaluate("deckEditor.state.sel[0].style.width") != w0
        # 加文字框、複製、刪除
        k0 = pg.evaluate("deck.slides[deck.cur].querySelectorAll(':scope > .el').length")
        pg.click("[data-act=addText]")
        pg.keyboard.type("新的文字")
        pg.keyboard.press("Escape")
        assert pg.evaluate("deckEditor.state.sel[0].textContent") == "新的文字"
        pg.keyboard.press("Control+d")
        assert pg.evaluate("deck.slides[deck.cur].querySelectorAll(':scope > .el').length") == k0 + 2
        pg.keyboard.press("Delete")
        assert pg.evaluate("deck.slides[deck.cur].querySelectorAll(':scope > .el').length") == k0 + 1
        # 字色（這個風格的顏色）、字大一點
        pg.evaluate("deckEditor.select([Array.from(deck.slides[deck.cur].querySelectorAll(':scope > .tx')).pop()])")
        pg.click("[data-act=color]")
        pg.click("#edSw button >> nth=3")
        assert pg.evaluate("deckEditor.state.sel[0].style.color")
        fs0 = float(pg.evaluate("deckEditor.state.sel[0].dataset.fs"))
        pg.click("[data-act=bigger]")
        assert float(pg.evaluate("deckEditor.state.sel[0].dataset.fs")) > fs0
        # 複製到下一頁貼上
        pg.keyboard.press("Control+c")
        pg.keyboard.press("Escape")
        pg.keyboard.press("ArrowRight")
        k1 = pg.evaluate("deck.slides[deck.cur].querySelectorAll(':scope > .el').length")
        pg.keyboard.press("Control+v")
        assert pg.evaluate("deck.slides[deck.cur].querySelectorAll(':scope > .el').length") == k1 + 1
        # 加頁、往前移、刪頁
        pg.click("[data-act=newSlide]")
        assert pg.evaluate("deck.slides.length") == n + 1 and pg.evaluate("deck.cur") == 3
        assert pg.evaluate("document.querySelectorAll('#edThumbs li').length") == n + 1
        pg.click("[data-act=upSlide]")
        assert pg.evaluate("deck.cur") == 2 and pg.evaluate("deck.slides[2].dataset.title") == "新的一頁"
        pg.click("[data-act=delSlide]")
        assert pg.evaluate("deck.slides.length") == n
        # 拖曳縮圖排順序
        t1 = pg.evaluate("deck.slides[1].dataset.title")
        pg.drag_and_drop("#edThumbs li:nth-child(2)", "#edThumbs li:nth-child(4)", target_position={"x": 80, "y": 80})
        assert pg.evaluate("deck.slides[3].dataset.title") == t1
        # 加圖片
        png = tmp_path / "red.png"
        import struct
        import zlib
        raw = b"".join(b"\x00" + b"\xc8\x28\x28" * 40 for _ in range(30))
        chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
        png.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 40, 30, 8, 2, 0, 0, 0))
                        + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
        with pg.expect_file_chooser() as fc:
            pg.click("[data-act=addImage]")
        fc.value.set_files([str(png)])
        pg.wait_for_function("deckEditor.state.sel.length === 1 && deckEditor.state.sel[0].tagName === 'IMG'")
        # 自動記住：重開還在
        pg.wait_for_timeout(700)
        pg.reload()
        pg.wait_for_timeout(500)
        assert "（改過）" in pg.evaluate("document.getElementById('deckStage').textContent")
        # 存檔（沒有 showSaveFilePicker 的瀏覽器：下載一份）
        pg.keyboard.press("e")
        pg.evaluate("window.showSaveFilePicker = undefined")
        with pg.expect_download() as dl:
            pg.keyboard.press("Control+s")
        out = tmp_path / "saved.html"
        dl.value.save_as(str(out))
        assert dl.value.suggested_filename.endswith("（修改）.html")
        pg.wait_for_timeout(600)
        assert not [k for k in pg.evaluate("Object.keys(localStorage)") if k.startswith("magic-deck2:magic")], \
            "存檔後瀏覽器裡記的修改要清掉（不然打開存好的檔又會再套一次）"
        doc = out.read_text(encoding="utf-8")
        assert "（改過）" in doc and 'class="editing"' not in doc and doc.count('<section class="slide') == n
        assert re.search(r'const DECK_ID = "magic-[0-9a-z]+"', doc)
        media = json.loads(re.search(r'<script id="media" type="application/json">(.*?)</script>', doc).group(1))
        assert any(k.startswith("u") for k in media), "加的圖片要存進檔案"
        p2 = ctx.new_page()
        p2.on("pageerror", lambda e: errs.append(str(e)))
        p2.goto("file://" + str(out))
        p2.wait_for_timeout(400)
        assert p2.evaluate("deck.slides.length") == n
        assert p2.evaluate("Array.from(document.querySelectorAll('#deckStage img[data-src^=u]'))"
                           ".every(i => i.naturalWidth > 0)")
        # 小視窗：工具列換行時，左邊的縮圖不會被蓋住
        p2.keyboard.press("e")
        p2.set_viewport_size({"width": 800, "height": 600})
        p2.wait_for_timeout(200)
        bar = p2.evaluate("document.getElementById('edBar').getBoundingClientRect().bottom")
        side = p2.evaluate("document.getElementById('edSide').getBoundingClientRect().top")
        assert abs(bar - side) < 2, (bar, side)
        assert p2.evaluate("document.getElementById('edBar').scrollWidth <= window.innerWidth + 1")
    finally:
        b.close()
        p.stop()
    assert not errs, errs
