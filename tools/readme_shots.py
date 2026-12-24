"""README 用的截圖、動畫（開發用）：開真的視窗、只用合成資料，存成 docs/images/*.png 和 story.gif（一顆樣品從頭到尾）。

    python tools/readme_shots.py [輸出資料夾]        # Linux：xvfb-run -a -s "-screen 0 1920x1080x24 -dpi 96" python …

介面改很多時重跑一次。圖裡不能有真實資料：這支只開範例（MAGIC_DATA 指到暫存資料夾，做完刪掉）。
SHOT_BASE64=1：把圖印進 log（在 GitHub Actions 的 Windows 上截、下載不了 artifact 時用）。
"""
import base64
import io
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from magic.yeep_core import tmpfiles as TMP  # noqa: E402

DATA = TMP.mkdtemp("magic_readme_")
os.environ["MAGIC_DATA"] = DATA
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "images"))
SIZE = (1440, 900)


def big_screen():
    """GitHub 的 Windows 螢幕只有 1024×768，視窗會被切掉：改成 1920×1080（只在 GitHub 上，不動使用者的電腦）。"""
    if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true":
        return
    import subprocess
    ps = "Set-DisplayResolution -Width 1920 -Height 1080 -Force"
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, errors="replace")
    import ctypes
    u = ctypes.windll.user32
    print("螢幕", u.GetSystemMetrics(0), u.GetSystemMetrics(1), r.returncode, (r.stderr or "")[:200], flush=True)


def pal(im, smooth=False):
    """256 色（檔案小很多）；用涵蓋最廣的選色，小塊的顏色（圖示、marker）才不會跑掉。smooth：有漸層的圖（首頁）用抖色，不然會一圈一圈的。"""
    from PIL import Image
    if smooth:
        return im.quantize(256, method=Image.Quantize.MEDIANCUT, kmeans=2, dither=Image.Dither.FLOYDSTEINBERG)
    return im.quantize(255, method=Image.Quantize.MAXCOVERAGE, kmeans=1, dither=Image.Dither.NONE)


def main():
    import tkinter as tk

    import matplotlib
    matplotlib.use("TkAgg")
    from PIL import ImageGrab

    from magic.gui import flake_demo as FD
    from magic.gui.app import App, prepare

    os.makedirs(OUT, exist_ok=True)
    big_screen()
    root = tk.Tk()
    root.withdraw()
    prepare(root)
    app = App(root, check_updates=False)
    root.deiconify()
    root.geometry(f"{SIZE[0]}x{SIZE[1]}+0+0")

    def pump(cond=lambda: False, limit=2.0):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < limit:
            root.update()
            if cond():
                return True
            time.sleep(0.01)
        return False

    def shot(name, win=root):
        win.lift()
        pump(limit=1.0)
        x, y = win.winfo_rootx(), win.winfo_rooty()
        img = ImageGrab.grab(bbox=(x, y, x + win.winfo_width(), y + win.winfo_height())).convert("RGB")
        small = pal(img, smooth=name == "home.png")
        small.save(os.path.join(OUT, name))
        print("saved", name, img.size, os.path.getsize(os.path.join(OUT, name)) // 1024, "KB", flush=True)
        if os.environ.get("SHOT_BASE64"):
            buf = io.BytesIO()
            small.save(buf, "PNG")
            b = base64.b64encode(buf.getvalue()).decode()
            print(f"==SHOT {name}==")
            for k in range(0, len(b), 4000):
                print(b[k:k + 4000])
            print("==END==", flush=True)

    pump(lambda: "Samples" in app.pages, 15)
    app.open_demo()
    app.set_ui_mode("簡單")                                # 給第一次來的人看：圖上面有一句話的結論
    for key, analysis, name in (("PPMS", "R–T 與 Tc", "ppms.png"), ("SQUID", "M–T 與 Tc", "squid.png"),
                                ("Raman", "石墨烯 G / 2D 峰", "raman.png")):
        app.segment.select(key)
        pump(limit=0.5)
        app.page(key).select_analysis(analysis)
        pump(limit=2.0)
        shot(name)
    app.set_ui_mode("完整")
    app.segment.select("Samples")
    sp = app.page("Samples")
    p = sp.open_demo()
    pump(lambda: not sp.scanning and sp.lib is not None and sp.lib.root == p["root"], 20)
    from magic.gui.samples_page import ImportDialog
    dlg = ImportDialog(sp)
    dlg.src.set(p["sheet"])
    dlg.read()
    pump(lambda: dlg.go.instate(["!disabled"]), 20)
    dlg.create()
    pump(lambda: sp.find("901") and sp.find("901").get("rec") is not None, 15)
    dlg.destroy()
    sp.tree.selection_set(sp.find("901")["key"])
    pump(limit=1.0)
    sp.set_view("visual")
    pump(lambda: len(sp._outlines.get(sp.sample["key"], [])) > 0, 5)
    sp.vis_goto(5)
    pump(limit=1.0)
    shot("samples.png")
    app.show_home()                                        # 今天想做什麼？
    pump(limit=1.0)
    shot("home.png")
    app.hide_home()
    app.segment.select("AFM")
    app.page("AFM").open_demo()
    pump(limit=2.0)
    shot("afm.png")
    app.segment.select("Flake")
    pg = app.pages["Flake"]
    done = []
    FD.start(pg, step_ms=100, on_done=lambda: done.append(1))
    if not pump(lambda: done, 60):
        raise SystemExit("範例沒有做完")
    win = getattr(app, "flake_win", None) or root
    win.deiconify()
    win.geometry(f"{SIZE[0]}x{SIZE[1]}+0+0")
    pump(limit=1.0)
    pg.sel = None                                          # 不要選取框、把手
    pg.fill_props()
    pg.show_step(4)
    pg.zoom_photo()
    shot("flake.png", win)
    pg.new_design(ask=False)
    story_gif(app, root, win, pump)
    app.close()


GIF_W, STEP_S = 960, 3.2


def story_gif(app, root, win, pump):
    """「▶ 一顆樣品從頭到尾」每一步一張 → 動畫。"""
    import gc

    from PIL import Image, ImageGrab

    from magic.gui import story as ST
    app._no_browser = True
    win.withdraw()
    root.deiconify()
    root.lift()
    ST.begin(app)
    if not pump(lambda: getattr(app, "_story", None) is not None, 60):
        raise SystemExit("範例沒有開始")
    panel, frames = app._story, []
    for i in range(len(panel.story.steps)):
        if not pump(lambda: panel.ready and panel.i == i, 90):
            raise SystemExit(f"範例第 {i + 1} 步沒有好")
        top = win if panel.story.steps[i][0] == "Flake" else root
        top.lift()
        panel.lift()
        pump(limit=1.2)
        x, y = top.winfo_rootx(), top.winfo_rooty()
        im = ImageGrab.grab(bbox=(x, y, x + SIZE[0], y + SIZE[1])).convert("RGB")
        frames.append(pal(im.resize((GIF_W, GIF_W * SIZE[1] // SIZE[0]), Image.LANCZOS)))
        if i < len(panel.story.steps) - 1:
            panel.next()
    path = os.path.join(OUT, "story.gif")
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=int(STEP_S * 1000), loop=0, optimize=False)
    panel.finish()
    gc.collect()
    print("saved story.gif", len(frames), os.path.getsize(path) // 1024, "KB", flush=True)
    if os.environ.get("SHOT_BASE64"):
        with open(path, "rb") as f:
            b = base64.b64encode(f.read()).decode()
        print("==SHOT story.gif==")
        for k in range(0, len(b), 4000):
            print(b[k:k + 4000])
        print("==END==", flush=True)


if __name__ == "__main__":
    try:
        main()
    finally:
        TMP.remove(DATA)
