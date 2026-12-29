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
    t._gen, t._job, t._busy, t._again, t._slow, t._rested, t._shown = 0, None, False, False, 0, False, True
    t._photos, t._stale, t._skip = {}, set(), set()
    t.sig, t.make = (lambda i: (ord(i), 10)), (lambda i: "圖 " + i)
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


def slow_run(monkeypatch, secs, local=False):
    """每個檔花 secs[i] 秒（假的時鐘）→ (畫好的, t, jobs)"""
    from magic.gui import list_thumbs as LT
    t, jobs, posts, works = make([list(secs)])
    t.local = local
    t._loaded = lambda i: True
    now = [0.0]
    monkeypatch.setattr(LT.time, "perf_counter", lambda: now[0])
    monkeypatch.setattr(LT.time, "sleep", lambda s: None)
    monkeypatch.setattr(LT, "_MADE", LT.OrderedDict())

    def draw(i):
        now[0] += secs[i]
        return "圖 " + i
    t.make = draw
    t.soon()
    run(jobs, posts, works)
    return t, jobs, posts, works


def test_slow_now_and_then_is_not_a_slow_folder(monkeypatch):
    t, jobs, _p, _w = slow_run(monkeypatch, {"a": 2, "b": 0.1, "c": 2, "d": 0.1})
    assert set(t._photos) == {"a", "b", "c", "d"} and not jobs


def test_slow_folder_stops_and_tries_only_once_more(monkeypatch):
    secs = {"a": 0.1, "b": 2, "c": 2, "d": 2, "e": 2}
    t, jobs, posts, works = slow_run(monkeypatch, secs)
    assert "d" not in t._photos and len(jobs) == 1          # 停下來，排了一次「等一下再試」
    run(jobs, posts, works)
    for _ in range(4):
        run(jobs, posts, works)
    assert not jobs and not works, "還是慢：不再讀"
    secs.update(dict.fromkeys(secs, 0.1))                   # 清單換了就重來
    # （changed() 會重設這兩個；它要真的 Tk 才跑得完）
    t._slow, t._rested = 0, False
    t.soon()
    for _ in range(3):
        run(jobs, posts, works)
    assert set(t._photos) == set(secs)


def test_samples_never_count_as_slow(monkeypatch):
    t, jobs, _p, _w = slow_run(monkeypatch, {"a": 2, "b": 2, "c": 2}, local=True)       # 不讀檔：電腦忙而已
    assert set(t._photos) == {"a", "b", "c"} and not jobs
