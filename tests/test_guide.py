"""v0.12 提示：按鈕說明（TIPS）、每一頁的步驟、功能搜尋（不需要 Tk 的部分）。"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from magic.gui import guide as G  # noqa: E402


def _button_texts():
    """magic/gui 裡所有寫死文字的按鈕：(檔名, 行號, 文字)。"""
    out = []
    gui = os.path.join(ROOT, "magic", "gui")
    for fn in sorted(os.listdir(gui)):
        if not fn.endswith(".py"):
            continue
        tree = ast.parse(open(os.path.join(gui, fn), encoding="utf-8").read())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            if name != "Button":
                continue
            for kw in node.keywords:
                if kw.arg == "text" and isinstance(kw.value, ast.Constant) and str(kw.value.value).strip():
                    out.append((fn, node.lineno, kw.value.value))
    return out


def test_every_literal_button_has_a_tip():
    """寫死文字的按鈕都要在 TIPS 找得到說明（GUI 自我測試會再照實際的頁面 / 視窗檢查一次）。"""
    scopes = [s for s in G.TIPS if s != "*"]
    missing = [f"{fn}:{ln} 「{t}」" for fn, ln, t in _button_texts() if not G.lookup(t, scopes)[0]]
    assert not missing, "這些按鈕沒有說明（在 magic/gui/guide.py 的 TIPS 加一行）：\n" + "\n".join(missing)


def test_norm():
    assert G.norm("📂 選資料夾…") == "選資料夾"
    assert G.norm("🧭 建議路線…") == "建議路線"
    assert G.norm("下一步：對位 →") == "下一步：對位"
    assert G.norm("↻") == "↻" and G.norm("▶") == "▶"
    assert G.norm("  ＋  新增   步驟 ") == "新增 步驟"


def test_lookup_scope_order_and_need():
    tip, need = G.lookup("📤 匯出 PPT", ["Samples", "App"])
    assert "簡報" in tip and need == "先在左邊選一個樣品"
    tip2, need2 = G.lookup("📤 匯出 PPT", ["ExportDialog", "App"])
    assert ".pptx" in tip2 and need2 == ""
    assert G.lookup("取消", ["ExportDialog"])[0] == G.TIPS["*"]["取消"]
    assert G.lookup("▶ 繪圖", ["PPMS"])[0] == G.TIPS["_meas"]["▶ 繪圖"]      # PPMS → _meas → *
    assert G.lookup("⬆ 有新版 v9.9.9", ["App"])[0]                         # 有變數的文字用 re:
    assert G.lookup("☁ 試算表（12）", ["Samples"])[0]
    assert G.lookup("完全沒有這個按鈕", ["Samples"]) == ("", "")


def test_chain():
    assert G.chain(["ExportDialog"]) == ["ExportDialog", "Samples", "*"]
    assert G.chain(["EtchWizard", "App"]) == ["EtchWizard", "Etching", "_meas", "App", "*"]


def test_steps_are_well_formed():
    for key, steps in G.STEPS.items():
        assert steps, key
        for t, hint, done, targets in steps:
            assert t and hint and callable(done) and isinstance(targets, list), (key, t)
            for tg in targets:
                assert tg.startswith("@") or G.lookup(tg, [key] + [s for s in G.TIPS])[0], (key, tg)


class _Page:
    key = "PPMS"

    class data:
        files = []
    last = None


class _App:
    def __init__(self):
        self.state = {"used": []}


def test_progress():
    p, a = _Page(), _App()
    done, nxt = G.progress("PPMS", p, a)
    assert [d for _, d in done] == [False, False, False] and nxt == 0
    p.data.files = [{"path": "x.dat"}]
    p.last = {"result": 1}
    a.state["used"].append("PPMS:存圖")
    done, nxt = G.progress("PPMS", p, a)
    assert [d for _, d in done] == [True, True, True] and nxt is None
    assert G.progress("沒有這一頁", p, a) == ([], None)


def test_search_index_and_new():
    GB = G

    class App2(_App):
        current = None
    idx = GB.build_index(App2())
    titles = [e[0] for e in idx]
    assert "自動框" in titles and "R–T 與 Tc" in titles and "大照片（投影用）" in titles
    res = GB.search(idx, "厚度")
    assert res and all("厚度" in (e[0] + e[1] + e[2]) for e in res)
    assert GB.search(idx, "大照片")[0][0] == "大照片（投影用）"
    assert GB.search(idx, "自動框")[0][0] == "自動框"
    from magic.core.registry import load_analyses
    names = {(k, a.name) for k, v in load_analyses().items() for a in v}
    for ver, items in G.NEW.items():
        for scope, label, desc in items:                     # 按鈕（有說明）或分析功能的名稱
            assert desc and (G.lookup(label, [scope])[0] or (scope, label) in names), (ver, label)


def test_new_items(monkeypatch):
    import magic
    monkeypatch.setattr(magic, "__version__", "0.12.0")
    a = _App()
    assert G.new_items(a) == []                                   # 第一次用（沒有更新過）：不標「新」
    a.state["new_from"] = "0.11.1"
    items = G.new_items(a)
    assert any(l == "🔎 我想要" for _, _, l, _ in items) and all(v == "0.12.0" for v, *_ in items)
    assert any(l == "💾 存檔" for _, _, l, _ in G.new_items(a, "Flake"))
    assert not any(l == "💾 存檔" for _, _, l, _ in G.new_items(a, "PPMS"))
    a.state["used"].append(G.used_key("App", "🔎 我想要…"))
    assert not any(l == "🔎 我想要" for _, _, l, _ in G.new_items(a))


def test_dialog_steps_are_well_formed():
    for key, steps in G.DIALOG_STEPS.items():
        assert key in G.DIALOG_PAGE and steps, key
        for st in steps:
            t, hint, done, targets = st[:4]
            assert t and hint and callable(done) and targets, (key, t)
            assert len(st) == 5 and (st[4] is None or callable(st[4])), (key, t)
            for tg in targets:
                assert tg.startswith("@") or G.lookup(tg, [key])[0], (key, tg)


def test_resolve():
    class W:
        widgets = {"material": ("lab", "entry", "holder")}
        t_entries = ["e0", "e1"]
        slist = "listbox"
    assert G.resolve(W, "@widgets.material.1") == "entry"
    assert G.resolve(W, "@t_entries.0") == "e0" and G.resolve(W, "@slist") == "listbox"
    assert G.resolve(W, "@widgets.nothing.1") is None and G.resolve(W, "@t_entries.9") is None
    assert G.resolve(W, "寫入紀錄") is None
