"""截圖（開發用）：實際開視窗，用範例樣品（合成資料）截下樣品頁，檢查排版。

    python tools/screenshot.py [輸出資料夾]

GitHub Actions 的 perf.yml 會在 Windows / Linux 跑這支並把圖上傳成 artifact。
"""
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["MAGIC_DATA"] = tempfile.mkdtemp(prefix="magic_shot_")
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "screenshots")


def main():
    import tkinter as tk
    import matplotlib
    matplotlib.use("TkAgg")
    from PIL import ImageGrab
    from magic.gui.app import App, prepare
    from magic.gui import samples_page as SP

    os.makedirs(OUT, exist_ok=True)
    root = tk.Tk()
    root.withdraw()
    prepare(root)
    app = App(root, check_updates=False)
    root.deiconify()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{min(1600, sw)}x{min(960, sh - 40)}+0+0")

    def pump(cond=lambda: False, limit=2.0):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < limit:
            root.update()
            if cond():
                return True
            time.sleep(0.01)
        return False

    def shot(name, win=None):
        w = win or root
        w.lift()
        pump(limit=0.6)
        x, y = w.winfo_rootx(), w.winfo_rooty()
        img = ImageGrab.grab(bbox=(x, y, x + w.winfo_width(), y + w.winfo_height()))
        fp = os.path.join(OUT, name)
        img.save(fp)
        print("saved", fp, img.size)
        if os.environ.get("SHOT_BASE64"):              # 印進 log（artifact 下載不了的環境用）
            import base64
            import io
            buf = io.BytesIO()
            small = img.convert("RGB")
            if small.width > 1400:
                small = small.resize((1400, int(small.height * 1400 / small.width)))
            small.save(buf, "JPEG", quality=82)
            b = base64.b64encode(buf.getvalue()).decode()
            print(f"==SHOT {name}==")
            for k in range(0, len(b), 2000):
                print(b[k:k + 2000])
            print("==END==", flush=True)

    pump(lambda: "Samples" in app.pages, 10)
    if os.environ.get("SHOTS") == "v010" and os.environ.get("GITHUB_REF_NAME", "").endswith("tour"):
        return tour(app, root, pump, shot)
    if os.environ.get("SHOTS") == "v010":
        return v010(app, root, pump, shot)
    pg = app.page("Samples")
    app.segment.select("Samples")
    shot("01_empty.png")
    p = pg.open_demo()
    pump(lambda: not pg.scanning and pg.lib is not None and pg.lib.root == p["root"], 20)
    dlg = SP.ImportDialog(pg)
    dlg.src.set(p["sheet"])
    dlg.read()
    pump(lambda: dlg.go.instate(["!disabled"]), 20)
    shot("02_import_preview.png", dlg)
    dlg.create()
    pump(lambda: pg.find("901") and pg.find("901").get("rec") is not None, 15)
    dlg.destroy()
    pg.tree.selection_set(pg.find("901")["key"])
    pump(limit=1.0)
    shot("03_sample_overview.png")
    rec = pg.record()
    sid = next(s["id"] for s in rec["steps"] if s["folders"] == ["05 Lithography", "06 Lift Off"])
    pg.select_step(sid)
    pump(lambda: len(pg._imgs) >= 3, 5)
    shot("04_step_contact.png")
    pg.tree.selection_set(pg.find("904")["key"])
    pump(limit=0.8)
    shot("05_sample_review.png")
    rd = SP.ReviewDialog(pg)
    pump(limit=0.8)
    shot("06_review_dialog.png", rd)
    rd.destroy()
    # v0.7–v0.9
    pg.tree.selection_set(pg.find("901")["key"])
    pump(limit=0.6)
    sid = next(s["id"] for s in pg.record()["steps"] if s["kind"] == "contact")
    pg.tl.selection_set(sid)
    pump(limit=0.4)
    ed = pg.edit_selected_step()
    pump(limit=0.6)
    rie = next(r for r in ed.subrows if r["kind"] == "rie")
    rie["on"].set(True)
    rie["fs"].vars["hbn_nm"].set("43.8")
    ed.suggest(rie["fs"])
    pump(limit=0.5)
    shot("08_step_editor.png", ed)
    ed.destroy()
    sd = pg.toggle_state("hold")
    pump(limit=0.4)
    shot("09_hold_dialog.png", sd)
    sd.destroy()
    rd = pg.open_results()
    pump(limit=0.4)
    shot("10_results_dialog.png", rd)
    rd.destroy()
    pg.set_view("visual")
    pump(lambda: len(pg._outlines.get(pg.sample["key"], [])) > 0, 5)
    pg.vis_goto(5)
    pump(limit=0.8)
    shot("11_visual.png")
    xd = pg.open_export()
    pump(limit=0.6)
    shot("12_export_dialog.png", xd)
    xd.destroy()
    pg.set_view("detail")
    sy = pg.open_sync()
    pump(limit=0.4)
    shot("13_sync_dialog.png", sy)
    sy.destroy()
    app.segment.select("PPMS")
    shot("07_ppms_header.png")
    app.close()


def tour(app, root, pump, shot):
    """整體介面：每一頁開範例資料（合成的）、畫主要的分析各截一張（看整體操作流程用）。"""
    from magic.gui import samples_page as SP
    keys = ("Samples", "Flake", "Etching", "AFM", "PPMS", "SQUID", "Raman")
    for k in keys:
        app.page(k)
    pump(lambda: all(k in app.pages for k in keys), 15)
    app.open_demo()
    pump(lambda: all(p.data.files for k, p in app.pages.items() if getattr(p, "inst", None) and p.inst.source == "files"), 20)
    pump(lambda: app.pages["Etching"].data.df is not None, 10)
    want = {"SQUID": lambda a, n: ("mh" in n) if "M–H" in a else ("mt" in n),
            "Raman": lambda a, n: True}
    plan = [("PPMS", "R–T 與 Tc", "T01_ppms_rt.png"), ("PPMS", "多樣品 R–T 比較", "T02_ppms_compare.png"),
            ("SQUID", "M–T 與 Tc", "T03_squid_mt.png"), ("SQUID", "M–H 迴線", "T04_squid_mh.png"),
            ("Raman", "石墨烯 G / 2D 峰", "T05_raman_peaks.png"), ("Raman", "光譜檢視", "T06_raman_view.png"),
            ("Etching", "多時間線性擬合", "T07_etch_fit.png"), ("Etching", "蝕刻速率趨勢", "T08_etch_trend.png")]
    for key, name, fn in plan:
        app.segment.select(key)
        pump(limit=0.5)
        page = app.pages[key]
        a = next((x for x in page.analyses if x.name == name), None)
        if a is None:
            print("沒有這個分析", key, name)
            continue
        page.features.select(a.name)
        if page.inst.source == "files":
            kids = page.data.tree.get_children()
            f = want.get(key, lambda a, n: True)
            pick = [i for i in kids if f(a.name, page.data.tree.set(i, "name").lower())] or list(kids)[:2]
            page.data.tree.selection_set(pick)
        else:
            page.data.tree.selection_set(())
        gen0 = page.gen
        page.plot()
        pump(lambda: page.gen > gen0 and page.busy is None and page.last is not None, 30)
        pump(limit=1.0)
        shot(fn)
    pg = app.page("Samples")
    app.segment.select("Samples")
    p = pg.open_demo()
    pump(lambda: not pg.scanning and pg.lib is not None and pg.lib.root == p["root"], 20)
    dlg = SP.ImportDialog(pg)
    dlg.src.set(p["sheet"])
    dlg.read()
    pump(lambda: dlg.go.instate(["!disabled"]), 20)
    dlg.create()
    pump(lambda: pg.find("901") and pg.find("901").get("rec") is not None, 15)
    dlg.destroy()
    pg.tree.selection_set(pg.find("901")["key"])
    pump(limit=1.2)
    shot("T09_samples.png")
    app.segment.select("Etching")
    pump(limit=0.6)
    try:
        wz = app.pages["Etching"].data.new_record()
        pump(limit=1.0)
        shot("T10_etch_wizard.png", wz)
        wz.destroy()
    except Exception as e:
        print("蝕刻精靈", e)
    app.segment.select("Flake")
    pump(limit=1.0)
    shot("T11_flake_page.png")
    app.close()


def v010(app, root, pump, shot):
    """v0.10 的新頁面：Flake 定位（每一步）、建議路線預覽、AFM、說明卡片、窄視窗的切換列。"""
    from magic.gui import flake_dialogs as FD
    from magic.gui import afm_page as AP
    from magic.gui.help_cards import open_help
    from magic.testdata import afm_flake, flake_scene
    tmp = tempfile.mkdtemp(prefix="magic_v010_")
    sc = flake_scene(os.path.join(tmp, "scene"))
    app.segment.select("Flake")
    pump(limit=0.8)
    pg = app.pages["Flake"]
    shot("20_flake_empty.png")
    pg.load_template(sc["template"])
    pg.set_sample_pos(*sc["pos"])
    pump(limit=0.6)
    shot("21_flake_layout.png")
    sd = FD.StageDialog(pg)
    sd.text.delete("1.0", "end")
    sd.text.insert("1.0", "chip corner\t1000.000\t2000.000\nsample\t7000.000\t6000.000\n")
    sd.parse()
    pump(limit=0.4)
    shot("22_stage_dialog.png", sd)
    sd.destroy()
    pg.show_step(1)
    pg.add_photo(sc["photo"])
    for i, (px, um) in enumerate(sc["markers"][:3]):
        pg.set_point(i, px, um)
    pump(limit=0.5)
    pg.start_mode("pt", 3)
    q = pg.photo_to_um(sc["markers"][3][0])
    u, v = pg.canvas.w2s(q[0], q[1])
    pg.canvas._show_loupe(int(u), int(v))
    shot("23_align_points.png")
    pg.cancel_mode()
    pg.set_point(3, *sc["markers"][3])
    pg.solve_alignment()
    pump(limit=0.6)
    shot("24_align_done.png")
    pg.show_step(2)
    pg.wand_at(*sc["flake_center"])
    pg.auto_others()
    pg.zoom_sample()
    pump(limit=0.6)
    shot("25_trace.png")
    pg.show_step(3)
    a = pg.add_array(n=4, w=1.0, s=2.0)
    pg.zoom_sample()
    pump(limit=0.6)
    shot("26_contacts.png")
    res = pg.suggest_routes(sync=True)
    ctx = dict(pg.last_routes[1], contacts=pg.last_routes[1]["contact_polys"])
    prev = FD.RoutePreview(pg, res, ctx)
    pump(limit=1.0)
    shot("27_route_preview.png", prev)
    prev.apply()
    pg.zoom_all()
    pump(limit=0.6)
    shot("28_routes_all.png")
    pg.zoom_sample(tight=False)
    pump(limit=0.6)
    shot("29_routes_field.png")
    pg.show_step(4)
    pump(limit=0.5)
    shot("30_export.png")
    td = FD.TemplateDialog(pg)
    pump(limit=0.4)
    shot("31_template_dialog.png", td)
    td.destroy()
    ld = FD.LayerDialog(pg)
    pump(limit=0.4)
    shot("32_layer_dialog.png", ld)
    ld.destroy()
    p = afm_flake(os.path.join(tmp, "afm"))
    app.segment.select("AFM")
    ap = app.pages["AFM"]
    ap.set_folder(os.path.dirname(p), select=p)
    pump(limit=1.2)
    shot("33_afm.png")
    # v0.13.1：大螢幕放到最大、模擬 Windows 螢幕縮放（matplotlib 3.10）：AFM 的色條緊貼影像、profile 完整
    geo = root.geometry()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.maxsize(4000, 3000)
    root.geometry(f"{min(2550, sw)}x{min(1350, sh - 40)}+0+0")
    pump(limit=1.2)
    shot("33b_afm_big.png")
    root.geometry(geo)
    pump(limit=0.8)
    from magic.gui import mpl_dpi
    r0 = float(getattr(ap.canvas, "device_pixel_ratio", 1.0) or 1.0)
    mpl_dpi.simulate(ap.canvas, r0 + 0.5)
    pump(limit=1.0)
    shot("33c_afm_hidpi.png")
    mpl_dpi.simulate(ap.canvas, r0)
    pump(limit=0.8)
    ny, nx = ap.z.shape
    ap.meas_var.set("boxes")
    ap._meas_changed()
    ap.boxes = [("sub", 2, 2, 25, 25), ("sub", nx - 25, ny - 25, nx - 3, ny - 3), ("top", nx * 0.42, ny * 0.35, nx * 0.66, ny * 0.6)]
    ap.draw_image()
    ap.measure()
    pump(limit=0.6)
    shot("34_afm_boxes.png")
    ap.meas_var.set("line")
    ap._meas_changed()
    ap.nlines.set(5)
    ap.measure()
    pump(limit=0.6)
    shot("35_afm_parallel.png")
    ap.nlines.set(1)
    ap.meas_var.set("map")
    ap._meas_changed()
    pump(limit=0.6)
    shot("36_afm_map.png")
    ap.meas_var.set("line")
    ap.vars["level"][0].set(dict(AP.LEVELS)["three"])
    ap._combo_changed("level")
    ap._meas_changed()
    pump(limit=0.6)
    shot("37_afm_three.png")
    ap.vars["level"][0].set(dict(AP.LEVELS)["plane"])
    ap._combo_changed("level")
    ap.boxes = []
    ap.meas_var.set("boxes")
    ap._meas_changed()                       # 還沒有框 → 自動判讀、問要不要套用
    pump(limit=0.6)
    body = ap.mid_sf.body
    y = ap.box_frame.winfo_rooty() - body.winfo_rooty()
    ap.mid_sf.canvas.yview_moveto(max(0.0, (y - 40) / max(body.winfo_height(), 1)))
    pump(limit=0.6)
    shot("40_afm_autobox.png")
    ap.apply_suggest()
    ap.note_var.set("自動框")
    ap.save_record()
    ap.meas_var.set("line")
    ap._meas_changed()
    ap.note_var.set("一條線")
    ap.save_record()
    pump(limit=0.4)
    ap.mid_sf.canvas.yview_moveto(1.0)
    pump(limit=0.6)
    shot("41_afm_history.png")
    ap.mid_sf.canvas.yview_moveto(0.0)
    hc = open_help(app, "Flake")
    pump(limit=0.6)
    shot("38_help_flake.png", hc)
    hc.destroy()
    # 匯出 PPT 視窗的「🎨 網頁簡報」分頁（v0.11）
    sp = app.page("Samples")
    app.segment.select("Samples")
    demo = sp.open_demo()
    pump(lambda: not sp.scanning and sp.lib is not None and sp.lib.root == demo["root"], 20)
    s0 = sp.find("901") or (sp.lib.samples[0] if sp.lib.samples else None)
    if s0:
        sp.refresh_list(select=s0["key"])
        pump(limit=0.6)
    xd = sp.open_export()
    xd.nb.select(xd.html_tab)
    pump(limit=0.8)
    shot("42_export_html.png", xd)
    # v0.11.1：步驟清單的「大照片」欄
    xd.nb.select(0)
    kids = xd.steps.get_children()
    big = next((i for i in kids if "轉移" in xd.steps.set(i, "step")), kids[min(1, len(kids) - 1)] if kids else None)
    if big and not xd.steps.set(big, "big"):
        xd.toggle_big(big)
    pump(limit=0.6)
    shot("43_export_bigphoto.png", xd)
    if big:
        xd.toggle_big(big)
    xd.destroy()
    # v0.11.1：一次跳過 8 版的更新視窗（正常大小、縮到最小）
    many = [(f"9.{k}.0", "2026-12-01", [f"第 {k} 版的說明 {j}：" + "很長的一句話，" * 10 for j in range(5)])
            for k in range(8, 0, -1)]
    app._no_update_apply = True
    ud = app.show_update_prompt({"current": "9.0.0", "latest": "9.8.0", "since": many})
    pump(limit=0.6)
    shot("44_update_prompt.png", ud)
    mw, mh = ud.minsize()
    ud.geometry(f"{mw}x{mh}")
    pump(limit=0.6)
    shot("45_update_prompt_min.png", ud)
    ud.done("later")
    app.state.pop("skip_version", None)
    # v0.11.1：AFM 影像 Ctrl + 滾輪放大後
    from magic.core.plotzoom import zoom_axes
    app.segment.select("AFM")
    pump(limit=0.6)
    x0, x1 = ap.ax_img.get_xlim()
    y0, y1 = ap.ax_img.get_ylim()
    for _ in range(4):
        zoom_axes(ap.ax_img, x0 + (x1 - x0) * 0.55, y0 + (y1 - y0) * 0.45, 0.8)
    ap.canvas.draw_idle()
    pump(limit=0.6)
    shot("46_afm_zoomed.png")
    # v0.12：提示列、按鈕說明、我想要…、帶我走一次、復原、舊電腦模式、設定 → 外觀
    from magic.gui import tips
    app.segment.select("PPMS")
    pump(limit=0.8)
    pp = app.pages["PPMS"]
    b = tips.find_button(pp.mid, "▶ 繪圖")
    if b is not None:
        tips.manager().show(b)
    pump(limit=0.4)
    shot("47_ppms_tip.png")
    tips.manager().hide()
    fd = app.open_finder()
    fd.var.set("厚度")
    pump(limit=0.4)
    shot("48_finder.png", fd)
    fd.destroy()
    app.segment.select("Flake")
    pump(limit=0.6)
    tour = app.start_tour("Flake", demo=False)
    pump(limit=0.8)
    shot("49_flake_tour.png")
    tour.finish()
    from magic.core import autosave
    fpg = app.pages["Flake"]
    fpg.changed(redraw=False)
    fpg._autosave(sync=True)
    dlg = app.show_recover(autosave.pending())
    pump(limit=0.4)
    shot("50_recover.png", dlg)
    dlg.done("no")
    dlg = app.suggest_low_power(["CPU 只有 2 核", "記憶體 4.0 GB"])
    pump(limit=0.4)
    shot("51_low_power.png", dlg)
    dlg.done("no")
    from magic.gui.settings_dialog import SettingsDialog
    sd = SettingsDialog(app, "外觀")
    pump(limit=0.6)
    shot("52_settings_look.png", sd)
    sd.destroy()
    # v0.12.1：步驟編輯視窗的暫存復原、匯出 PPT 視窗與蝕刻精靈裡的導覽
    try:
        app.segment.select("Samples")
        pump(limit=0.6)
        s901 = sp.find("901") or (sp.lib.samples[0] if sp.lib and sp.lib.samples else None)
        if s901 is not None:
            sp.refresh_list(select=s901["key"])
            pump(limit=0.6)
            rec = sp.record(s901)
            if rec and rec.get("steps"):
                ed = sp.open_step_editor(s901, rec, rec["steps"][0])
                ed.notes.insert("end", "\n給教授：這一步重做過一次。" * 4)
                ed.write_draft(sync=True)
                ed.destroy()
                dlg = app.show_recover(autosave.pending())
                pump(limit=0.4)
                shot("54_recover_step.png", dlg)
                dlg.done("no")
            xd2 = sp.open_export()
            pump(limit=0.8)
            t2 = xd2.start_tour()
            t2.next()
            t2.next()
            pump(limit=0.8)
            shot("55_export_tour.png", xd2)
            t2.finish()
            xd2.destroy()
        app.segment.select("Etching")
        pump(limit=0.6)
        wz2 = app.pages["Etching"].data.new_record()
        pump(limit=0.8)
        t3 = wz2.start_tour()
        t3.next()
        t3.next()
        pump(limit=0.8)
        shot("56_etch_tour.png", wz2)
        wz2.close()
    except Exception as e:                        # 截圖工具：一張失敗不要整個停掉
        print("v0.12.1 截圖失敗：", repr(e))
    app.segment.select("AFM")
    root.geometry("1100x700")
    pump(limit=1.0)
    shot("39_narrow_header.png")
    mw, mh = root.minsize()
    root.geometry(f"{mw}x{mh}")
    app.segment.select("PPMS")
    pump(limit=1.0)
    shot("53_min_ppms.png")
    # v0.12.4：開檔按鈕的「可以讀什麼」、還沒選資料夾時的提示
    try:
        b = tips.find_button(app.pages["PPMS"].data, "選檔案")
        if b is not None:
            tips.manager().show(b)
        pump(limit=0.4)
        shot("57_file_hint.png")
        tips.manager().hide()
        from magic.gui.app import default_window
        root.geometry("%dx%d" % default_window(root.winfo_screenwidth(), root.winfo_screenheight()))
        pump(limit=1.0)
        shot("58_empty_hint.png")
        b = tips.find_button(app.pages["Flake"].frames()[0], "選範本檔（DXF / GDS）")
        app.segment.select("Flake")
        pump(limit=0.8)
        if b is not None and b.winfo_ismapped():
            tips.manager().show(b)
        pump(limit=0.4)
        shot("59_flake_file_hint.png")
        tips.manager().hide()
    except Exception as e:
        print("v0.12.4 截圖失敗：", repr(e))
    app.close()


if __name__ == "__main__":
    main()
