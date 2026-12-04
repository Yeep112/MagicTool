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


def test_snap_guides_and_align(deck_path):
    """v0.26：拖曳 / 拉大小吸附（別的東西的邊、一樣的間距、同寬）、對齊與等距、格線（G）。"""
    path, n = deck_path
    p, b = _browser()
    errs = []
    try:
        ctx = b.new_context(viewport={"width": 1280, "height": 720})
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("file://" + path)
        pg.wait_for_timeout(300)
        pg.evaluate("localStorage.clear()")
        pg.reload()
        pg.wait_for_timeout(300)
        pg.keyboard.press("e")
        pg.click("[data-act=newSlide]")                     # 空白的一頁：只有我們放的東西
        pg.evaluate("""(() => {
            const sl = deck.slides[deck.cur];
            Array.from(sl.querySelectorAll(':scope > .el')).forEach(e => e.remove());
            const mk = (id, x, y, w, h) => { const d = document.createElement('div'); d.className = 'el box'; d.id = id;
              d.setAttribute('style', `left:${x}px;top:${y}px;width:${w}px;height:${h}px;background:#ccd`); sl.appendChild(d); return d; };
            mk('bA', 200, 300, 200, 120); mk('bB', 900, 640, 200, 120); mk('bC', 1400, 300, 200, 120);
            deckEditor.select([]); })()""")
        assert pg.evaluate("document.getElementById('edBar').offsetHeight") < 60, "1280 寬工具列要一行放得下（加了 ▦ 對齊）"

        def scr(x, y):
            return pg.evaluate(f"[deck.ox + {x} * deck.f, deck.oy + {y} * deck.f]")

        def g(i):
            return pg.evaluate(f"(() => {{ const s = document.getElementById('{i}').style; return [parseFloat(s.left), parseFloat(s.top),"
                               f" parseFloat(s.width), parseFloat(s.height)]; }})()")

        def drag(i, dx, dy, alt=False, check=None):
            x0, y0, w, h = g(i)
            sx, sy = scr(x0 + w / 2, y0 + h / 2)
            f = pg.evaluate("deck.f")
            pg.mouse.move(sx, sy)
            if alt:
                pg.keyboard.down("Alt")
            pg.mouse.down()
            pg.mouse.move(sx + dx * f, sy + dy * f, steps=8)
            seen = check() if check else None
            pg.mouse.up()
            if alt:
                pg.keyboard.up("Alt")
            return seen
        # 1) B 拖到 A 的上緣附近（差 4 px）：吸附到 300，出現粉紅對齊線
        seen = drag("bB", 0, 300 - 640 + 4, check=lambda: pg.evaluate("document.querySelectorAll('.ed-guide').length"))
        assert g("bB")[1] == pytest.approx(300, abs=0.2) and seen >= 1
        assert pg.evaluate("document.querySelectorAll('.ed-guide,.ed-gap,.ed-tag').length") == 0, "放開後對齊線要消失"
        # 2) 按住 Alt：不吸附
        drag("bB", 0, 10, alt=True)                          # 10 px 本來會吸回 300（門檻 7 個螢幕 pixel）
        assert g("bB")[1] == pytest.approx(310, abs=1.2)
        drag("bB", 0, -9)
        assert g("bB")[1] == pytest.approx(300, abs=0.2)
        # 3) 一樣的間距：A(200–400)、C(1400–1600) 中間 → B 放在 (400+1400-200)/2 = 800，標間距 400
        x0 = g("bB")[0]
        seen = drag("bB", 800 - x0 + 5, 0, check=lambda: pg.evaluate("Array.from(document.querySelectorAll('.ed-tag')).map(t => t.textContent)"))
        assert g("bB")[0] == pytest.approx(800, abs=0.2), g("bB")
        assert seen and seen.count("400") >= 2, seen
        # 4) 拉右邊的把手：寬度和 A 一樣時吸附、標「同寬」（離其他邊很遠的地方）
        pg.evaluate("deckEditor.select([document.getElementById('bB')]); document.getElementById('bB').style.top = '700px'; deckEditor.select([document.getElementById('bB')])")
        pg.evaluate("document.getElementById('bB').style.width = '150px'; deckEditor.select([document.getElementById('bB')])")
        hx, hy = pg.evaluate("(() => { const r = document.querySelector('.ed-h[data-h=e]').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()")
        f = pg.evaluate("deck.f")
        pg.mouse.move(hx, hy)
        pg.mouse.down()
        pg.mouse.move(hx + 47 * f, hy, steps=6)
        tags = pg.evaluate("Array.from(document.querySelectorAll('.ed-tag')).map(t => t.textContent)")
        pg.mouse.up()
        assert g("bB")[2] == pytest.approx(200, abs=0.2) and "同寬" in tags, (g("bB"), tags)
        # 5) 對齊：選 A、B → 靠左；選一個 → 對齊頁面（左右置中）
        pg.evaluate("deckEditor.select([document.getElementById('bA'), document.getElementById('bB')])")
        pg.click("[data-act=layout]")
        assert pg.evaluate("document.getElementById('edLay').classList.contains('open')")
        assert pg.evaluate("document.querySelector('[data-act=disH]').disabled"), "等距要三個以上"
        pg.click("[data-act=layL]")
        assert g("bA")[0] == g("bB")[0] == pytest.approx(200)
        assert pg.evaluate("document.getElementById('edLay').classList.contains('open')"), "對齊的小視窗可以連按"
        pg.evaluate("deckEditor.select([document.getElementById('bC')])")
        pg.click("[data-act=layHC]")
        assert g("bC")[0] == pytest.approx(860)
        # 6) 等距：三個左右排好
        pg.evaluate("""(() => { const s = (i, x, y) => { const e = document.getElementById(i); e.style.left = x + 'px'; e.style.top = y + 'px'; };
            s('bA', 100, 500); s('bB', 420, 500); s('bC', 1500, 500);
            deckEditor.select(['bA', 'bB', 'bC'].map(i => document.getElementById(i))); })()""")
        pg.click("[data-act=disH]")
        xa, xb, xc = g("bA")[0], g("bB")[0], g("bC")[0]
        assert (xb - (xa + 200)) == pytest.approx(xc - (xb + 200), abs=0.2)
        # 6b) 同寬 / 同高 / 同大小：以第一個選的為準（v0.27）
        pg.evaluate("""(() => { const s = (i, w, h) => { const e = document.getElementById(i); e.style.width = w + 'px'; e.style.height = h + 'px'; };
            s('bA', 260, 90); s('bB', 120, 200); s('bC', 300, 50);
            deckEditor.select(['bA', 'bB'].map(i => document.getElementById(i))); })()""")
        assert pg.evaluate("document.querySelector('[data-act=sameW]').disabled") is False
        pg.click("[data-act=sameW]")
        assert g("bB")[2] == pytest.approx(260) and g("bB")[3] == pytest.approx(200), "同寬只改寬"
        pg.evaluate("deckEditor.select(['bA', 'bC'].map(i => document.getElementById(i)))")
        pg.click("[data-act=sameH]")
        assert g("bC")[3] == pytest.approx(90) and g("bC")[2] == pytest.approx(300)
        pg.evaluate("deckEditor.select(['bC', 'bA', 'bB'].map(i => document.getElementById(i)))")
        pg.click("[data-act=sameWH]")
        assert g("bA")[2:] == pytest.approx([300, 90]) and g("bB")[2:] == pytest.approx([300, 90])
        pg.keyboard.press("Control+z")
        assert g("bB")[2:] == pytest.approx([260, 200]), "同大小要可以復原"
        pg.evaluate("deckEditor.select([document.getElementById('bA')])")
        assert pg.evaluate("document.querySelector('[data-act=sameW]').disabled"), "只選一個不能同寬"
        pg.keyboard.press("Escape")                         # 關小視窗
        assert not pg.evaluate("document.getElementById('edLay').classList.contains('open')")
        # 7) 格線：G 開 / 關、記住；對齊格線時移動到格線上
        pg.keyboard.press("Escape")
        pg.keyboard.press("g")
        assert pg.evaluate("deckEditor.prefs.grid") == 40
        assert pg.evaluate("getComputedStyle(document.querySelector('.ed-grid')).display") == "block"
        assert json.loads(pg.evaluate("localStorage.getItem('magic-deck2:prefs')"))["grid"] == 40
        pg.evaluate("deckEditor.select([])")
        pg.evaluate("(() => { const e = document.getElementById('bB'); e.style.left = '1013px'; e.style.top = '853px'; })()")
        drag("bB", 31, 11)
        x, y = g("bB")[:2]
        assert x % 40 == pytest.approx(0, abs=0.2) and y % 40 == pytest.approx(0, abs=0.2), (x, y)
        pg.keyboard.press("g")
        assert pg.evaluate("deckEditor.prefs.grid") == 0
        assert pg.evaluate("getComputedStyle(document.querySelector('.ed-grid')).display") == "none"
        # 格線不會存進檔案
        assert "ed-grid" not in pg.evaluate("deckEditor.serialize()")
    finally:
        b.close()
        p.stop()
    assert not errs, errs
