"""v0.121.0：圖卡——排版（直的、橫的 16:9）、很長的字和很多數字不會跑到外面、檔名、只有自己按才會出去。"""
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

pytest.importorskip("tkinter")
from PIL import Image  # noqa: E402

from magic.gui import share_card as RC  # noqa: E402

NUMS = [("Tc", "7.203 K", "50%"), ("RRR", "1.9", "R 室溫 / R 正常態"), ("ΔTc", "0.31 K", "90% → 10%")]


def _pic(w=1444, h=900):
    return Image.new("RGB", (w, h), "#ffffff")


def _info(**k):
    return dict(dict(title="R–T 與 Tc", sub="synthetic", say="冷到 7.23 K 附近，電阻突然掉下來。", nums=NUMS, key="PPMS", icon="R–T 與 Tc", foot="2026-12-27"), **k)


def _margins_clean(im):
    """標題列以下，左右留白的地方只能是紙的顏色（有字跑出去就會抓到）。"""
    bg = tuple(int(RC.PAPER[i:i + 2], 16) for i in (1, 3, 5))
    for x0, x1 in ((0, RC.PAD - 6), (RC.W - RC.PAD + 6, RC.W)):
        part = im.crop((x0, RC.HEAD + 1, x1, im.height))
        assert part.getextrema() == tuple((v, v) for v in bg), (x0, part.getextrema())


@pytest.mark.parametrize("shape", ["tall", "wide"])
def test_card_sizes_and_margins(shape):
    im = RC.compose(_info(), _pic(), shape)
    assert im.mode == "RGB" and im.width == RC.W and (im.height == 900 if shape == "wide" else im.height > 1100)
    _margins_clean(im)


@pytest.mark.parametrize("shape", ["tall", "wide"])
def test_long_words_and_many_numbers_stay_inside(shape):
    long = "石墨烯／氮化硼超晶格 TaS2 接觸電阻的溫度相依性、很長很長的標題" * 3
    many = [(f"第 {k} 個很長的名稱", f"{k}.234567×10¹² cm⁻²", "補充說明也很長，會換行，再長就省略" * 2) for k in range(12)]
    im = RC.compose(_info(title=long, sub="a_very_long_file_name_" * 8, say="這一句話很長。" * 40, nums=many), _pic(1444, 5000), shape)
    _margins_clean(im)
    assert im.height <= RC.HEAD + 760 + RC.MAX_FIG


def test_empty_parts_take_no_room():
    full, bare = RC.compose(_info(), _pic()), RC.compose(_info(say="", nums=[], foot="", icon="沒有這個圖"), _pic())
    assert bare.height < full.height - 150
    assert RC.room(_info(say="", nums=[]), "wide")[0] > RC.room(_info(), "wide")[0]      # 沒有字：圖用整個寬度
    assert RC.room(_info(), "tall")[1] == 0
    assert RC._nums(dict(nums=[("a", "", ""), None, ("b", "1"), ("c",)])) == [("b", "1")]


def test_dollar_signs_are_not_math():
    RC.compose(_info(title="a$b$c_{x}", sub="$x", nums=[("$n$", "1 $", "")]), _pic(400, 200))      # 檔名有 $ 不能當成數學式


def test_file_name():
    assert RC.file_name(_info(sub="901_RT.dat、902_RT.dat 等 3 個")) == "901_RT_圖卡.png"
    assert RC.file_name(_info(sub="", title="R–H：磁阻 / Hall")) == "R–H：磁阻_Hall_圖卡.png"
    assert RC.file_name(dict(sub="", title="")) == "result_圖卡.png"


def test_card_stays_on_this_computer():
    """卡片只有使用者自己按才會出去：不連網、不叫別的程式、AI 沒有工具可以拿。"""
    with open(os.path.join(ROOT, "magic", "gui", "share_card.py"), encoding="utf-8") as fh:
        s = fh.read()
    assert not re.search(r"\b(urllib|requests|socket|subprocess|webbrowser)\b", s)
    ai = os.path.join(ROOT, "magic", "ai")
    for f in os.listdir(ai):
        if f.endswith(".py"):
            with open(os.path.join(ai, f), encoding="utf-8") as fh:
                t = fh.read()
            assert "share_card" not in t and "card_info" not in t, f
