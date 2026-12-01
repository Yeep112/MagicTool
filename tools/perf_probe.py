"""效能分析（開發用）：實際開視窗，用 cProfile 找出「切換機台」與「蝕刻動畫」最花時間的地方。

    python tools/perf_probe.py

GitHub Actions 的 perf.yml 會在真的 Windows / Mac 上跑這支，結果印在 log 裡。只用合成資料。
"""
import cProfile
import io
import os
import pstats
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["MAGIC_DATA"] = tempfile.mkdtemp(prefix="magic_perf_")


def top(prof, n=25, key="cumulative"):
    s = io.StringIO()
    st = pstats.Stats(prof, stream=s)
    st.strip_dirs().sort_stats(key).print_stats(n)
    return s.getvalue()


def main():
    import tkinter as tk
    import matplotlib
    matplotlib.use("TkAgg")
    from magic.gui.app import App, prepare
    from magic.core.registry import INSTRUMENTS

    root = tk.Tk()
    root.withdraw()
    prepare(root)
    app = App(root, check_updates=False)
    root.deiconify()
    root.geometry("1500x900+0+0")

    def pump(cond, limit=30.0):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < limit:
            root.update()
            if cond():
                return True
            time.sleep(0.005)
        return False

    pump(lambda: all(k in app.pages for k in [*INSTRUMENTS, "Samples"]), 15)
    app.open_demo()
    pump(lambda: all(p.data.files for p in app.pages.values() if getattr(p, "inst", None) and p.inst.source == "files"), 15)
    pump(lambda: app.pages["Etching"].data.df is not None, 10)
    for key in INSTRUMENTS:                      # 每台畫一張圖（和自我測試一樣）
        app.segment.select(key)
        page = app.pages[key]
        if page.inst.source == "files":
            kids = page.data.tree.get_children()
            page.data.tree.selection_set(list(kids)[:2])
        gen0 = page.gen
        page.plot()
        pump(lambda: page.gen > gen0 and page.busy is None, 30)
    pump(lambda: False, 1.0)

    # ---------------- 切換機台 ----------------
    print("=" * 70)
    print("切換機台：每次 select + update 的時間（ms），以及拆開來量")
    keys = list(INSTRUMENTS)
    rows = []
    prof = cProfile.Profile()
    for _ in range(4):
        for key in keys:
            t0 = time.perf_counter()
            prof.enable()
            app.segment.select(key)
            t1 = time.perf_counter()
            root.update_idletasks()
            t2 = time.perf_counter()
            root.update()
            prof.disable()
            t3 = time.perf_counter()
            rows.append((key, (t1 - t0) * 1e3, (t2 - t1) * 1e3, (t3 - t2) * 1e3))
    print(f"{'機台':8s} {'select':>8s} {'idle':>8s} {'update':>8s} {'合計':>8s}")
    for k, a, b, c in rows:
        print(f"{k:8s} {a:8.1f} {b:8.1f} {c:8.1f} {a + b + c:8.1f}")
    print(top(prof, 15, "cumulative"))

    # ---------------- 拆開量：只換左 / 中 / 右其中一欄 ----------------
    def count(w):
        return 1 + sum(count(c) for c in w.winfo_children())

    print("=" * 70)
    print("每一欄的元件數，以及只把那一欄拿掉再放回去的時間（ms，update 合計）")
    names = ("左（功能清單）", "中（檔案 + 參數）", "右（圖 + 文字結果）")
    for key in keys:
        app.segment.select(key)
        root.update()
        page = app.pages[key]
        cells = []
        for i, f in enumerate(page.frames()):
            ts = []
            for _ in range(5):
                f.grid_remove()
                root.update()
                t = time.perf_counter()
                f.grid()
                root.update()
                ts.append((time.perf_counter() - t) * 1e3)
            cells.append(f"{names[i]} {count(f)} 個元件 {sorted(ts)[2]:.1f}")
        print(f"{key:8s} " + "　".join(cells))
    # 右欄再細分：圖（matplotlib 畫布）本身
    for key in keys:
        app.segment.select(key)
        root.update()
        rp = app.pages[key].right
        w = rp.canvas.get_tk_widget()
        ts = []
        for _ in range(5):
            rp.host.itemconfigure(rp._win, state="hidden")
            root.update()
            t = time.perf_counter()
            rp.host.itemconfigure(rp._win, state="normal")
            root.update()
            ts.append((time.perf_counter() - t) * 1e3)
        print(f"{key:8s} 只重新顯示圖（{w.winfo_width()}×{w.winfo_height()}）：{sorted(ts)[2]:.1f} ms")

    # ---------------- 中欄再細分：每個子元件拿掉再放回去 ----------------
    def remap_ms(w):
        mgr = w.winfo_manager()
        if mgr not in ("pack", "grid"):
            return None
        info = w.pack_info() if mgr == "pack" else w.grid_info()
        cont = info.pop("in", None) or w.master             # 自動換行的按鈕列：按鈕放在裡面的「行」
        if mgr == "pack":
            info["in_"] = cont
        sib = [c for c in cont.pack_slaves()] if mgr == "pack" else []
        ts = []
        for _ in range(3):
            (w.pack_forget if mgr == "pack" else w.grid_remove)()
            root.update()
            t = time.perf_counter()
            if mgr == "pack":
                if w not in sib:
                    return None
                i = sib.index(w)
                nxt = sib[i + 1] if i + 1 < len(sib) else None
                w.pack(**info, **({"before": nxt} if nxt is not None else {}))
            else:
                w.grid()
            root.update()
            ts.append((time.perf_counter() - t) * 1e3)
        return sorted(ts)[1]

    def walk(w, depth, out, prefix=""):
        for c in w.winfo_children():
            if not c.winfo_manager() or not c.winfo_ismapped():
                continue
            ms = remap_ms(c) if depth <= 4 else None
            if ms is not None:
                out.append((ms, f"{prefix}{c.winfo_class()}({count(c)})", str(c)[-40:]))
            if depth < 4:
                walk(c, depth + 1, out, prefix + "  ")

    for key in ("PPMS", "Etching"):
        app.segment.select(key)
        root.update()
        out = []
        walk(app.pages[key].mid, 1, out)
        print(f"--- {key} 中欄：最花時間的子元件（ms、類別(元件數)）")
        for ms, cls, name in sorted(out, reverse=True)[:14]:
            print(f"  {ms:6.1f}  {cls:40s} {name}")

    # ---------------- 蝕刻動畫 ----------------
    print("=" * 70)
    print("蝕刻動畫：每一格的時間（ms）")
    ep = app.pages["Etching"]
    app.segment.select("Etching")
    root.update()
    wz = ep.data.new_record()
    for k, v in dict(material="hBN", line_width="200", steps="3x20", mat_before="80.1, 79.9, 80.3",
                     mat_out="45.2, 45.8, 45.0", marker_before="50.2 50.0", marker_out="53.1, 52.9").items():
        try:
            wz.vars[k].set(v)
        except Exception:
            pass
    pump(lambda: False, 1.0)
    for i in range(7):
        wz.select_stage(i)
        root.update()
    pump(lambda: False, 0.5)
    frames = []
    prof = cProfile.Profile()
    prof.enable()
    wz.play_etch()
    t0 = last = time.perf_counter()
    while wz._anim is not None and time.perf_counter() - t0 < 15:
        root.update()
        now = time.perf_counter()
        frames.append((now - last) * 1e3)
        last = now
        time.sleep(0.002)
    prof.disable()
    big = sorted(range(len(frames)), key=lambda i: -frames[i])[:8]
    print(f"共 {len(frames)} 次 update；最長的幾次：" + "、".join(f"#{i} {frames[i]:.0f}" for i in big))
    c = wz.canvas
    print(f"畫布上的物件數：{len(c.find_all())}")
    t = time.perf_counter()
    for _ in range(20):
        c.redraw()
    root.update_idletasks()
    print(f"redraw() 平均 {(time.perf_counter() - t) / 20 * 1e3:.1f} ms（不含螢幕更新）")
    t = time.perf_counter()
    for _ in range(20):
        c.redraw()
        root.update()
    print(f"redraw() + update 平均 {(time.perf_counter() - t) / 20 * 1e3:.1f} ms")
    print(top(prof, 30, "cumulative"))
    print(top(prof, 20, "tottime"))
    try:
        user_delays(app, root, pump)
    except Exception:
        import traceback
        traceback.print_exc()
    app.close()


def _ms(fn, n=1):
    t = time.perf_counter()
    for _ in range(n):
        fn()
    return (time.perf_counter() - t) / n * 1e3


def user_delays(app, root, pump):
    """v0.15：使用者實際會感覺到的延遲：第一次打開每一頁、改參數到圖更新、AFM 每種量法、拖線、
    拉視窗大小、復原、整批時畫面有沒有停住。"""
    import tkinter as tk  # noqa: F401
    from magic.gui.app import default_window, min_window
    print("=" * 70)
    print("v0.15 使用者感覺得到的延遲（ms）")
    # ---- 改參數 → 圖更新（自動重畫：含 350 ms 的等打字時間）
    for key, name, k, vals in (("PPMS", "R–T 與 Tc", "T_range", ("2, 11", "2, 12")),
                               ("Raman", "石墨烯 G / 2D 峰", "G_win", ("1540, 1620", "1550, 1620"))):
        app.segment.select(key)
        root.update()
        pg = app.pages[key]
        pg.features.select(name)
        kids = pg.data.tree.get_children()
        pg.data.tree.selection_set(list(kids)[:2])
        pump(lambda: pg.busy is None, 20)
        for v in vals:
            g0 = pg.gen
            t = time.perf_counter()
            pg.panel().vars[k].set(v)
            pump(lambda: pg.gen > g0 and pg.busy is None, 20)
            print(f"  {key} 改「{k}」→ 圖更新：{(time.perf_counter() - t) * 1e3:.0f}（含等打字 350）")
        t = _ms(lambda: (pg.undo(), root.update()))
        print(f"  {key} Ctrl+Z：{t:.1f}")
    # ---- AFM
    from magic.testdata import afm_flake
    p = afm_flake(os.path.join(tempfile.mkdtemp(prefix="magic_perf_afm_"), "afm"))
    app.segment.select("AFM")
    root.update()
    ap = app.pages["AFM"]
    t = time.perf_counter()
    ap.set_folder(os.path.dirname(p), select=p)
    pump(lambda: ap.z is not None, 20)
    pump(lambda: False, 0.3)
    print(f"  AFM 開檔到畫好：{(time.perf_counter() - t) * 1e3:.0f}")
    prof = cProfile.Profile()
    for mode in ("line", "boxes", "map", "rect", "rough", "line"):
        ap.meas_var.set(mode)
        prof.enable()
        t = _ms(lambda: (ap._meas_changed(), root.update()))
        prof.disable()
        tm = _ms(ap.measure, 3)
        print(f"  AFM 切到「{mode}」：{t:.0f}；之後每次重算 measure() {tm:.0f}")
    print(top(prof, 18, "cumulative"))
    print(f"  AFM draw_image()：{_ms(lambda: (ap.draw_image(), root.update()), 3):.0f}")
    try:
        from matplotlib.backend_bases import MouseEvent  # noqa: F401
        (c0, r0), (c1, r1) = ap.line
        ax = ap.ax_img

        class E:
            def __init__(self, c, r):
                self.inaxes = ax
                self.xdata, self.ydata = c * ap.img.dx, r * ap.img.dy
                self.x, self.y = ax.transData.transform((self.xdata, self.ydata))
                self.button = 1
                self.key = None
                self.dblclick = False
        ap._press_ev(E(c1, r1))
        ts = []
        for i in range(20):
            t = time.perf_counter()
            ap._move_ev(E(c1 - i, r1 + i * 0.5))
            root.update()
            ts.append((time.perf_counter() - t) * 1e3)
        ap._release_ev(E(c1 - 20, r1 + 10))
        root.update()
        print(f"  AFM 拖線每一格：中位數 {sorted(ts)[10]:.0f}、最慢 {max(ts):.0f}")
    except Exception as e:
        print("  AFM 拖線：量不到", e)
    # ---- 拉視窗大小：每一頁從最小拉到預設（重排要多久、有沒有一直重排）
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    mn, df = "%dx%d" % min_window(sw, sh), "%dx%d" % default_window(sw, sh)
    prof = cProfile.Profile()
    for key in app.keys():
        app.segment.select(key)
        root.update()
        out = []
        if key == "PPMS":
            prof.enable()
        for g in (mn, df):
            t = time.perf_counter()
            root.geometry(g)
            root.update()
            n = 0
            t1 = time.perf_counter()
            while root.tk.dooneevent(2) and n < 5000:          # 2 = DONT_WAIT：還有事件就一直做
                n += 1
                if time.perf_counter() - t1 > 3:
                    break
            out.append(f"{g} {(time.perf_counter() - t) * 1e3:.0f}（之後還有 {n} 個事件）")
        if key == "PPMS":
            prof.disable()
        print(f"  拉視窗 {key:8s} " + "　".join(out))
    print("  拉視窗（PPMS）最花時間的地方：")
    print(top(prof, 22, "cumulative"))
    # ---- 整批：跑的時候畫面停多久
    pg = app.pages["PPMS"]
    app.segment.select("PPMS")
    root.update()
    pg.features.select("R–T 與 Tc")
    from magic.gui.batch_dialog import BatchDialog
    dlg = BatchDialog(pg)
    dlg.scope.set("all")
    dlg.figs.set(True)
    gaps, last = [], [time.perf_counter()]

    def beat():
        now = time.perf_counter()
        gaps.append((now - last[0]) * 1e3)
        last[0] = now
        if dlg.result is None:
            root.after(10, beat)
    root.after(10, beat)
    t = time.perf_counter()
    dlg.start()
    pump(lambda: dlg.result is not None, 120)
    print(f"  整批 {len(dlg.all_paths)} 個檔案：{(time.perf_counter() - t) * 1e3:.0f}；畫面最長停 {max(gaps or [0]):.0f}")
    dlg.close()


if __name__ == "__main__":
    main()
