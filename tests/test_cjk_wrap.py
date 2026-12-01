"""中英混排換行（magic/gui/cjk_wrap.py）：只用假的字寬，不需要 tkinter。"""
from magic.gui import cjk_wrap as C


def meas(s):
    return sum(16 if C.is_cjk(c) else 8 for c in s)


WARN = "⚠ 左右邊緣差 3.54 nm：頂面不平（可能是楔形、氣泡、殘膠，或校正沒有去乾淨），可以換位置、或用平台框選比較"
HINT = ("像 Gwyddion 的 Three Point Level：在影像上拖綠色十字移動（或打座標），每一點取半徑內的平均；"
        "校正後三點一樣高（逐行校正會再動一點，要完全一樣就把逐行校正設成「不校正」）。")


def _lines(text, width):
    out = C.wrap(text, width, meas).split("\n")
    for ln in out:
        assert meas(ln) <= width, (ln, meas(ln), width)
    return out


def test_first_line_is_full():
    """以前在「3.54」後面的空白斷開，第一行只剩幾個字。"""
    for text in (WARN, HINT):
        for width in (240, 300, 400, 520):
            lines = _lines(text, width)
            assert len(lines) >= 2
            for ln in lines[:-1]:
                assert meas(ln) >= 0.75 * width, (width, ln)


def test_no_punct_at_line_start_or_open_at_end():
    for text in (WARN, HINT):
        for width in range(120, 600, 7):
            lines = _lines(text, width)
            for ln in lines[1:]:
                assert ln[:1] not in C.CLOSE, (width, ln)
            for ln in lines[:-1]:
                assert ln[-1:] not in C.OPEN, (width, ln)


def test_text_is_kept():
    for text in (WARN, HINT):
        for width in range(60, 600, 11):
            got = C.wrap(text, width, meas)
            assert got.replace("\n", "").replace(" ", "") == text.replace(" ", "")


def test_english_words_not_split():
    path = "C:/Users/User/SynologyDrive/00 Users/01 Yeep/00 Samples/11 NbSe2 project/202/04 AFM"
    lines = _lines(path, 260)
    assert lines == ["C:/Users/User/SynologyDrive/00", "Users/01 Yeep/00 Samples/11", "NbSe2 project/202/04 AFM"]
    for width in range(100, 300, 9):
        lines = _lines("一二三四 Gwyddion 五六七八九十", width)
        assert any("Gwyddion" in ln for ln in lines), (width, lines)


def test_long_token_is_split_by_char():
    url = "https://example.com/" + "a" * 80
    lines = _lines(url, 160)
    assert "".join(lines) == url and len(lines) >= 4


def test_no_wrap_and_paragraphs():
    assert C.wrap("a  b\n  c", 0, meas) == "a  b\n  c"
    assert C.wrap("短的", 400, meas) == "短的"
    got = C.wrap("  第一段開頭有空白\n第二段", 400, meas)
    assert got == "  第一段開頭有空白\n第二段"
    assert C.wrap("", 100, meas) == ""


def test_tokens():
    assert C.tokens("差 3.54 nm：頂") == ["差", " ", "3.54", " ", "nm", "：", "頂"]
