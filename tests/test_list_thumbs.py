"""清單前面的小圖（v0.125.0）：正在畫的時候又捲動，新露出來的列畫完要接著補；以前就一直空著。"""
import pytest


def make(rows):
    pytest.importorskip("tkinter")
    from types import SimpleNamespace

    from magic.gui.list_thumbs import ListThumbs
    t = ListThumbs.__new__(ListThumbs)
    jobs, posts, works = [], [], []
    t.app = SimpleNamespace(dead=False, submit=works.append, post=lambda m: posts.append(m[1]), low_power=False)
    t.tree = SimpleNamespace(after=lambda ms, fn: jobs.append(fn) or len(jobs), winfo_ismapped=lambda: True)
    t.key, t.w, t.h, t.local = "Samples", 44, 20, True
    t._gen, t._job, t._busy, t._again, t._slow, t._shown = 0, None, False, False, 0, True
    t._photos, t._stale, t._skip = {}, set(), set()
    t.sig, t.make = (lambda i: ("test", i)), (lambda i: "圖 " + i)
    t.visible = lambda: list(rows[0])
    t._put = lambda gen, got: t._photos.update({i: (k, im) for i, k, im in got})
    return t, jobs, posts, works


def run(jobs, posts, works):
    for q in (jobs, works, posts):
        while q:
            q.pop(0)()


def test_rows_that_appear_while_drawing_are_filled():
    rows = [["a", "b"]]
    t, jobs, posts, works = make(rows)
    t.soon()
    jobs.pop(0)()                                   # 開始畫 a、b
    assert t._busy and len(works) == 1
    rows[0] = ["b", "c"]                            # 還在畫就捲動，露出 c
    t.soon()
    jobs.pop(0)()
    assert not jobs and len(works) == 1             # 一次只有一個背景工作
    run(jobs, posts, works)
    assert jobs, "畫完要再看一次"
    run(jobs, posts, works)
    run(jobs, posts, works)
    assert set(t._photos) == {"a", "b", "c"}
    assert not (jobs or works or t._busy or t._again), "都有了就停，不會一直跑"
