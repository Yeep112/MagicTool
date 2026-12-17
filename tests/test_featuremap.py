"""v0.66 功能地圖：快捷鍵、同義字搜尋、使用次數、分組、匯出 CSV（不開視窗）。"""
import csv

from magic.gui import featuremap as FM
from magic.yeep_core import tmpfiles


class _App:
    def __init__(self):
        self.state = {}


E1 = ("存圖", "PPMS", "把圖存成 PNG（Ctrl+S）", "PPMS", ("button", "存圖"))
E2 = ("⇩ 匯出 PPT", "Flake 定位", "整份匯出成投影片", "Flake", ("button", "⇩ 匯出 PPT"))
E3 = ("✕ 刪除", "Flake 定位 →「⋯ 更多 ▾」裡面", "刪除選到的形狀（Delete）", "Flake", ("button", "✕ 刪除"))
E4 = ("R–T 與 Tc", "PPMS", "電阻對溫度", "PPMS", ("analysis", "R–T 與 Tc"))
IDX = [E1, E2, E3, E4]


def test_keys_of():
    assert FM.keys_of(E1) == "Ctrl+S"
    assert FM.keys_of(E2) == ""
    assert FM.keys_of(("找", "x", "打字找（F1 或 Ctrl + K）", "App", ("button", "找"))) == "F1 / Ctrl+K"


def test_synonym_search():
    app = _App()
    assert FM.search(app, IDX, "輸出")[0] is E2
    assert E3 in FM.search(app, IDX, "刪掉")
    assert FM.search(app, IDX, "沒有這個字") == []


def test_use_counts_rank_and_groups():
    app = _App()
    FM.add_use(app, [FM.entry_key(E4)])
    FM.add_use(app, [FM.entry_key(E4)])
    assert FM.uses(app, E4) == 2 and FM.uses(app, E1) == 0
    g = FM.groups(app, IDX, current="Flake")
    assert g[0][0] == "★ 你最常用的" and g[0][1] == [E4]
    assert g[1][0] == "Flake 定位" and len(g[1][1]) == 2          # 目前這一頁排在「最常用」後面；「更多」裡的也算這一頁
    ppms = dict(g)["PPMS"]
    assert ppms[0] is E4                                         # 用過的排前面


def test_cap():
    app = _App()
    FM.add_use(app, [f"k{i}" for i in range(FM.MAX_COUNTS + 20)])
    assert len(FM.counts(app)) == FM.MAX_COUNTS


def test_export_csv():
    app = _App()
    FM.add_use(app, [FM.entry_key(E1)])
    d = tmpfiles.mkdtemp("magic_fm_")
    try:
        p = f"{d}/x.csv"
        assert FM.export_csv(app, IDX, p) == 4
        with open(p, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        assert rows[0][3] == "用過幾次" and rows[1][2] == "存圖" and rows[1][3] == "1" and rows[1][4] == "Ctrl+S"
    finally:
        tmpfiles.remove(d)


def test_findhelp_typos_nearest_misses_and_migration():
    """v0.66（yeep-core findhelp）：打錯一個字、找不到時最接近的、找不到的字記下來、舊的 state["use_n"] 搬到 UseLog。"""
    app = _App()
    assert FM.search(app, IDX, "投影比")[0] is E2 and not app._finder_nearest      # 打錯一個字（投影片）
    near = FM.search(app, IDX, "zzqq 刪除")
    assert app._finder_nearest and E3 in near and len(near) <= 3
    assert [m["q"] for m in FM.misses(app).list()] == ["zzqq 刪除"]
    assert FM.search(app, IDX, "存圖") and not app._finder_nearest
    old = _App()
    old.state["use_n"] = {FM.entry_key(E4): 5}
    assert FM.uses(old, E4) == 5 and "use_n" not in old.state       # 搬過去了
    FM.add_use(old, [FM.entry_key(E4)])
    assert FM.uses(old, E4) == 6 and FM.usage_log(old).top(1) == [FM.entry_key(E4)]
    assert FM.synonyms(app)[0][0] == "圖"


def test_literal_word_beats_synonym():
    """打「大照片」：標題有「大照片」的排在只有同義字「圖」的前面（雲端 selftest 抓到的）。"""
    app = _App()
    big = ("⇧ 開大照片", "Flake 定位", "讀很大的照片", "Flake", ("button", "⇧ 開大照片"))
    layer = ("圖層表", "Flake 定位", "看 / 改每種材料的圖層編號", "Flake", ("button", "▤ 圖層表"))
    for _ in range(5):
        FM.add_use(app, [FM.entry_key(layer)])
    assert FM.search(app, [layer, big], "大照片")[0] is big
