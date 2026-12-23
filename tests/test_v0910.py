"""v0.91.0：開軟體後在背景建其他頁面，一頁和下一頁中間要真的有空檔（先等排版做完，再空一段時間）。
不開視窗：直接讀程式、用假的 root 跑那一小段。"""
import ast
import os

APP = os.path.join(os.path.dirname(os.path.dirname(__file__)), "magic", "gui", "app.py")


def _method(name):
    tree = ast.parse(open(APP, encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(name)


def test_prebuild_does_not_chain_with_a_bare_timer():
    src = ast.unparse(_method("_prebuild"))
    assert "after(PREBUILD_STEP_MS" not in src, "建完一頁不能直接 after(200)：慢的電腦上排版還沒做完計時器就到了"
    assert "self._prebuild_next(" in src
    assert "self.root.after(1000, self._prebuild)" in src          # 使用者正在操作：等停下來再建


def test_prebuild_next_waits_for_idle_then_gap():
    class TclError(Exception):
        pass

    class Root:
        def __init__(self):
            self.idle, self.timers = [], []

        def after_idle(self, f):
            self.idle.append(f)

        def after(self, ms, f):
            self.timers.append((ms, f))

    class App:
        dead = False

        def _prebuild(self):
            pass

    mod = ast.Module(body=[_method("_prebuild_next")], type_ignores=[])
    ns = {"tk": type("tk", (), {"TclError": TclError}), "PREBUILD_STEP_MS": 200}
    exec(compile(ast.fix_missing_locations(mod), APP, "exec"), ns)
    a = App()
    a.root = Root()
    ns["_prebuild_next"](a)
    assert len(a.root.idle) == 1 and not a.root.timers, "要先排空檔工作，還不能開始計時"
    a.root.idle[0]()
    assert [ms for ms, _ in a.root.timers] == [200]
    a2 = App()
    a2.root = Root()
    ns["_prebuild_next"](a2)
    a2.dead = True                                   # 軟體關掉了：不再排下一頁
    a2.root.idle[0]()
    assert not a2.root.timers
