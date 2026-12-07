"""v0.48 加快設計（取代 KLayout + Engauge Digitizer 一步一步手動做的事）：

  ‧ 髒東西（氣泡、殘膠）：照片上自動找、點一下 / 描一個手動標、點掉；可以隱藏（藏起來還是會避開）
  ‧ 沿 flake 長邊排一排 contact（自動轉到垂直長邊、橫跨 flake、避開髒東西），末端圓角
  ‧ 製程規則：兩次曝光（鍍不同金屬）不能碰、外圍引線間距、一個 marker 最多一根、壓到髒東西
影像處理、規則檢查都在背景或 layout/（不碰 Tk）；這裡是面板、按鈕、畫布。
"""
from __future__ import annotations

import copy
import math
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout import dirt as DT
from ..layout import electrodes as E
from ..layout import fabrules as FR
from ..layout import geom
from ..layout import project as P
from . import theme as T
from .widgets import WrapRow, fit_label

KEY = "Flake"
DIRT_MAX_SIDE = 2400              # 找髒東西時照片縮到最長邊幾 pixel（小顆的才看得到；舊電腦也還跑得動）
SIDES = {"one": "一邊出線", "two": "兩邊交錯出線"}


# ============================================================================ 髒東西
def dirt_items(pg):
    lst = pg.d.get("dirt")
    if not isinstance(lst, list):
        lst = []
        pg.d["dirt"] = lst
    return lst


def default_level(pg):
    lv = pg.d.get("dirt_level") or "soft"
    return lv if lv in DT.LEVELS else "soft"


def add_dirt(pg, pts, src="manual", area=None):
    pts = geom.snap(geom.dedupe(pts))
    if len(pts) < 3 or abs(geom.area(pts)) < 1e-6:
        return None
    it = {"id": E.new_id("d"), "pts": pts.tolist(), "src": src, "level": "auto",
          "area": round(float(area if area is not None else abs(geom.area(pts))), 4)}
    dirt_items(pg).append(it)
    return it


def counts(pg):
    c = {"must": 0, "soft": 0, "ignore": 0}
    dl = default_level(pg)
    for it in dirt_items(pg):
        c[DT.level_of(it, dl)] += 1
    return c


def summary(pg):
    lst = dirt_items(pg)
    if not lst:
        return "還沒有標髒東西"
    c = counts(pg)
    vis = "" if pg.show.get("dirt", True) else "（藏起來了，還是會避開）"
    return f"髒東西 {len(lst)} 個：必須避開 {c['must']}、盡量避開 {c['soft']}、只標記 {c['ignore']}{vis}"


def refresh(pg):
    lab = getattr(pg, "dirt_lab", None)
    if lab is not None:
        try:
            lab.configure(text=summary(pg))
        except tk.TclError:
            pass


def obstacles(pg):
    """→ (必須避開, 盡量避開) 的髒東西多邊形（藏起來也算：隱藏只是不畫）。"""
    must, soft, _ = DT.split(dirt_items(pg), default_level(pg))
    return must, soft


def set_show(pg, on):
    pg.show["dirt"] = bool(on)
    pg.st["show_dirt"] = bool(on)
    v = getattr(pg, "vis_vars", {}).get("dirt")
    if v is not None and bool(v.get()) != bool(on):
        v.set(bool(on))
    v2 = getattr(pg, "dirt_show_var", None)
    if v2 is not None and bool(v2.get()) != bool(on):
        v2.set(bool(on))
    refresh(pg)
    pg.canvas.redraw_soon()


def set_level(pg, lv):
    if lv not in DT.LEVELS:
        return False
    if pg.d.get("dirt_level") == lv:
        return True
    pg.snapshot()
    pg.d["dirt_level"] = lv
    refresh(pg)
    pg.changed()
    return True


def draw(pg, cv, photos_on=False):
    if not pg.show.get("dirt", True):
        return 0
    n = 0
    dl = default_level(pg)
    for it in dirt_items(pg):
        pts = it.get("pts") or []
        if len(pts) < 3:
            continue
        b = geom.bbox(pts)
        if not cv.visible(b, 2.0):
            continue
        lv = DT.level_of(it, dl)
        col = {"must": "#b91c1c", "soft": DT.COLOR, "ignore": "#9ca3af"}[lv]
        cv.poly(pts, fill="" if photos_on else "#fde68a", outline=col, width=2 if lv == "must" else 1,
                dash=None if lv != "ignore" else (2, 2), tags=("dirt",))
        if (b[2] - b[0]) * cv.s < 6:                      # 太小看不到：畫一個圈圈提醒在哪裡
            u, v = cv.w2s((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            cv.cv.create_oval(u - 5, v - 5, u + 5, v + 5, outline=col, width=1, tags=("dirt",))
        n += 1
    return n


def _jobs(pg, all_photos):
    if all_photos:
        photos = [p for p in pg.d.get("photos", []) if p.get("affine")]
    else:
        ph = pg.photo()
        photos = [ph] if ph is not None and ph.get("affine") else []
    out = []
    for ph in photos:
        aff = P.photo_affine(ph)
        out.append({"path": ph["path"], "aff": aff, "um_px": aff.info()["um_per_px_x"], "name": ph.get("name", "")})
    out.sort(key=lambda j: j["um_px"])                     # 高倍率先（看得比較清楚）
    return out


def _inputs(pg):
    """背景要用的東西（主執行緒先複製好）：描好的 flake（分區算背景）、外面的 flake（整片不找）、範本（邊緣不找）。"""
    regions = [np.asarray(f["pts"], float) for f in pg.d.get("flakes", []) if f.get("role") in ("target", "stack")]
    others = [np.asarray(f["pts"], float) for f in pg.d.get("flakes", []) if f.get("role") == "other"]
    tpl = [np.asarray(s.pts, float) for s, _ in pg.placed() if s.tag == "template"]
    params = {k: pg.st.get("dirt_" + k) for k in ("k", "min_um2", "max_um2")}
    return regions, others, tpl, params


def _load(path, max_side=DIRT_MAX_SIDE):
    from PIL import Image
    with Image.open(path) as im:
        im.load()
        im = im.convert("RGB")
        W, H = im.size
        f = min(1.0, max_side / max(W, H))
        if f < 1.0:
            im = im.resize((max(1, round(W * f)), max(1, round(H * f))), Image.BOX)
        return np.asarray(im), f


def scan(jobs, regions, others, tpl, params, image_of=None):
    """背景執行緒可以用：每張照片找髒東西 → [dict(pts(µm), area, src)]（高倍率照片的範圍裡，低倍率找到的不要）。"""
    from scipy import ndimage

    from ..layout import autoalign as AA
    from ..layout import flakes as FL
    from .flake_autoalign import to_small
    found, covered = [], []
    for j in jobs:
        if image_of is not None:
            img, f = image_of(j["path"])
        else:
            img, f = _load(j["path"])
        aff = to_small(j["aff"], f) if f != 1.0 else j["aff"]
        inv = aff.inverse()
        H, W = img.shape[:2]
        excl = FL.rasterize([inv(p) for p in others], img.shape) if others else np.zeros((H, W), bool)
        if others:
            excl = ndimage.binary_dilation(excl, iterations=2)
        try:
            sb = AA.scalebar(img)
            if sb:
                excl |= ~AA.overlay_mask(img.shape, sb)
        except Exception:                                  # noqa: BLE001 - 找不到比例尺就算了
            pass
        um_px = j["um_px"] / f
        res = DT.detect(img, um_px, exclude=excl, edges=[inv(p) for p in regions],
                        bands=[inv(p) for p in tpl], p=params)
        foot = aff(np.array([[0, 0], [W, 0], [W, H], [0, H]], float))
        for r in res:
            q = aff(np.asarray(r["px"], float))
            c = geom.centroid(q)
            if any(geom.inside(fp, c[0], c[1]) for fp in covered):
                continue
            found.append({"pts": q, "area": r["area"], "src": f"auto:{j['name']}"})
        covered.append(foot)
    return found


def find_dirt(pg, all_photos=False, on_done=None, sync=False):
    """在照片上找髒東西（背景做）。all_photos：每張對好的照片都找；sync：直接做完（自我測試）。"""
    jobs = _jobs(pg, all_photos)
    if not jobs:
        pg.app.status("先加 OM 照片並對位（第 2 步）：髒東西要照片對好才知道在設計圖的哪裡", "warn")
        return False
    regions, others, tpl, params = _inputs(pg)
    if sync:
        found = scan(jobs, regions, others, tpl, params, image_of=lambda p: (np.asarray(pg._image(p)), 1.0))
        return _done(pg, found, None, on_done)
    pg.app.status(f"找髒東西中…（{len(jobs)} 張照片，在背景做）")
    app = pg.app

    def work():
        try:
            found = scan(jobs, regions, others, tpl, params)
        except Exception as e:                             # noqa: BLE001 - 顯示給使用者
            msg = str(e)
            app.post(("call", lambda: _done(pg, None, msg, on_done)))
            return
        app.post(("call", lambda: _done(pg, found, None, on_done)))
    app.submit(work)
    return True


def _done(pg, found, err, on_done):
    if err is not None:
        pg.app.status(f"找髒東西失敗：{err}", "error")
        if on_done:
            on_done([])
        return []
    have = [{"pts": it["pts"]} for it in dirt_items(pg)]
    new = DT.merge_near(have + [{"pts": np.asarray(f["pts"], float).tolist(), "area": f["area"], "src": f["src"]}
                                for f in found])[len(have):] if found else []
    if not new:
        pg.app.status("沒有找到新的髒東西（可以把靈敏度調高，或用「✧ 點一下標」自己標）", "ok")
        if on_done:
            on_done([])
        return []
    pg.snapshot()
    added = [it for it in (add_dirt(pg, f["pts"], f.get("src", "auto"), f.get("area")) for f in new) if it]
    if not pg.show.get("dirt", True):
        set_show(pg, True)
    refresh(pg)
    pg.changed()
    pg.app.status(f"標出 {len(added)} 個髒東西（黃色）：繞線、contact 會避開；不要的用「✕ 點掉」，"
                  "整個藏起來勾掉「顯示髒東西」", "ok")
    if on_done:
        on_done(added)
    return added


def mark_at(pg, x, y):
    """點一下標一個髒東西：照片上用魔術棒長出那一顆（太大就不要）；長不出來 → 用一個小圓。"""
    r_um = float(pg.st.get("dirt_r") or 1.0)
    poly = None
    ph = pg.photo()
    if ph is not None and ph.get("affine"):
        try:
            from ..layout import flakes as FL
            img = np.asarray(pg._image(ph["path"]))
            aff = P.photo_affine(ph)
            px = aff.inverse()(np.array([x, y]))
            um_px = aff.info()["um_per_px_x"]
            lim_px = max(20, int(6.0 / max(um_px, 1e-6)))
            q = FL.magic_wand(img, px, tol=float(pg.st.get("dirt_tol") or 14.0),
                              limit=(px[0] - lim_px, px[1] - lim_px, px[0] + lim_px, px[1] + lim_px))
            if q is not None:
                um = aff(np.asarray(q, float))
                if 0.02 < abs(geom.area(um)) <= DT.DEFAULTS["max_um2"]:
                    poly = um
        except Exception:                                  # noqa: BLE001 - 照片讀不到：用小圓
            poly = None
    if poly is None:
        t = np.linspace(0, 2 * math.pi, 16, endpoint=False)
        poly = np.column_stack((x + r_um * np.cos(t), y + r_um * np.sin(t)))
    pg.snapshot()
    it = add_dirt(pg, poly, "manual")
    if not pg.show.get("dirt", True):
        set_show(pg, True)
    refresh(pg)
    pg.changed()
    if it:
        pg.app.status(f"標了一個髒東西（{it['area']:.2f} µm²）；可以一直點，Esc 結束", "ok")
    return it


def delete_at(pg, x, y, tol_px=8):
    lst = dirt_items(pg)
    best = None
    tol = tol_px / max(pg.canvas.s, 1e-9)
    for k, it in enumerate(lst):
        q = np.asarray(it["pts"], float)
        b = geom.bbox(q)
        if x < b[0] - tol or x > b[2] + tol or y < b[1] - tol or y > b[3] + tol:
            continue
        d = 0.0 if geom.inside(q, x, y) else geom.poly_dist(q, np.array([[x, y], [x + 1e-6, y], [x, y + 1e-6]]))
        if d <= tol and (best is None or d < best[0]):
            best = (d, k)
    if best is None:
        pg.app.status("這裡沒有髒東西（點黃色的那些）", "warn")
        return None
    pg.snapshot()
    it = lst.pop(best[1])
    refresh(pg)
    pg.changed()
    pg.app.status("拿掉一個髒東西（Ctrl+Z 復原）；可以一直點，Esc 結束", "ok")
    return it


def dirt_at(pg, x, y, tol_px=8):
    """(編號, 髒東西) 或 None：點的地方的那一顆（藏起來的不算）。"""
    if not pg.show.get("dirt", True):
        return None
    tol = tol_px / max(pg.canvas.s, 1e-9)
    best = None
    for k, it in enumerate(dirt_items(pg)):
        q = np.asarray(it["pts"], float)
        b = geom.bbox(q)
        if x < b[0] - tol or x > b[2] + tol or y < b[1] - tol or y > b[3] + tol:
            continue
        d = 0.0 if geom.inside(q, x, y) else float(np.min(np.hypot(q[:, 0] - x, q[:, 1] - y)))
        if d <= tol and (best is None or d < best[0]):
            best = (d, k, it)
    return None if best is None else (best[1], best[2])


def set_item_level(pg, it, lv):
    """v0.49：一顆髒東西自己的分級（auto = 照整體的設定）。"""
    if lv not in ("auto",) + tuple(DT.LEVELS):
        return False
    if (it.get("level") or "auto") == lv:
        return True
    pg.snapshot()
    it["level"] = lv
    refresh(pg)
    pg.changed()
    return True


ITEM_LEVELS = (("auto", "照整體設定"), ("must", "必須避開"), ("soft", "盡量避開"), ("ignore", "只標記（不用避開）"))


def dirt_menu(pg, e, x, y):
    """在髒東西上按右鍵：這一顆改分級、拿掉。→ 有沒有跳出選單。"""
    hit = dirt_at(pg, x, y)
    if hit is None:
        return False
    k, it = hit
    m = tk.Menu(pg.canvas.cv, tearoff=0)
    cur = it.get("level") or "auto"
    pg._dirt_menu_var = tk.StringVar(value=cur)
    m.add_command(label=f"髒東西（{float(it.get('area') or 0):.2f} µm²，{'自動找的' if str(it.get('src', '')).startswith('auto') else '手動標的'}）",
                  state="disabled")
    m.add_separator()
    for lv, t in ITEM_LEVELS:
        if lv == "auto":
            t = f"{t}（現在：{DT.LEVELS[default_level(pg)]}）"
        m.add_radiobutton(label=t, value=lv, variable=pg._dirt_menu_var,
                          command=lambda lv=lv, it=it: set_item_level(pg, it, lv))
    m.add_separator()
    m.add_command(label="拿掉這一顆", command=lambda it=it: _remove(pg, it))
    pg._dirt_menu = m
    xr = getattr(e, "x_root", None)
    yr = getattr(e, "y_root", None)
    if xr is None or yr is None:
        xr = pg.canvas.cv.winfo_rootx() + int(getattr(e, "x", 0))
        yr = pg.canvas.cv.winfo_rooty() + int(getattr(e, "y", 0))
    try:
        m.tk_popup(xr, yr)
    finally:
        try:
            m.grab_release()
        except tk.TclError:
            pass
    return True


def _remove(pg, it):
    lst = dirt_items(pg)
    if it in lst:
        pg.snapshot()
        lst.remove(it)
        refresh(pg)
        pg.changed()


def delete_all(pg):
    if not dirt_items(pg):
        return 0
    pg.snapshot()
    n = len(pg.d["dirt"])
    pg.d["dirt"] = []
    refresh(pg)
    pg.changed()
    pg.app.status(f"拿掉全部 {n} 個髒東西（Ctrl+Z 復原）", "ok")
    return n


def build_dirt_section(pg, f):
    pg._sec(f, "髒東西（氣泡、殘膠）")
    r = WrapRow(f, bg=T.CARD, padx=4)
    r.pack(fill="x")
    pg.dirt_find_btn = r.add(ttk.Button(r, text="⌕ 找髒東西（這張照片）", style=f"{KEY}.Ghost.TButton",
                                        command=lambda: find_dirt(pg)))
    r.add(ttk.Button(r, text="⌕ 全部照片找髒東西", style=f"{KEY}.Ghost.TButton", command=lambda: find_dirt(pg, True)))
    r2 = WrapRow(f, bg=T.CARD, padx=4)
    r2.pack(fill="x", pady=(4, 0))
    r2.add(ttk.Button(r2, text="✧ 點一下標", style=f"{KEY}.Small.TButton", command=lambda: pg.start_mode("dirt_mark")))
    r2.add(ttk.Button(r2, text="✏ 描髒東西", style=f"{KEY}.Small.TButton", command=lambda: pg.start_mode("poly", "dirt")))
    r2.add(ttk.Button(r2, text="✕ 點掉", style=f"{KEY}.Small.TButton", command=lambda: pg.start_mode("dirt_del")))
    r2.add(ttk.Button(r2, text="全部拿掉", style=f"{KEY}.Danger.TButton", command=lambda: delete_all(pg)))
    r3 = WrapRow(f, bg=T.CARD, padx=6)
    r3.pack(fill="x", pady=(4, 0))
    pg.dirt_show_var = tk.BooleanVar(value=bool(pg.show.get("dirt", True)))
    r3.add(ttk.Checkbutton(r3, text="顯示髒東西", variable=pg.dirt_show_var, style=f"{KEY}.TCheckbutton",
                           command=lambda: set_show(pg, pg.dirt_show_var.get())))
    cell = tk.Frame(r3, bg=T.CARD)
    tk.Label(cell, text="要", bg=T.CARD, font=T.font(9)).pack(side="left")
    pg.dirt_level_var = tk.StringVar(value=DT.LEVELS[default_level(pg)])
    cb = ttk.Combobox(cell, textvariable=pg.dirt_level_var, values=list(DT.LEVELS.values()), state="readonly", width=14)
    cb.pack(side="left", padx=(4, 0))
    cb.bind("<<ComboboxSelected>>", lambda e: set_level(pg, next(k for k, v in DT.LEVELS.items()
                                                                  if v == pg.dirt_level_var.get())))
    r3.add(cell)
    r4 = tk.Frame(f, bg=T.CARD)
    r4.pack(fill="x", pady=(4, 0))
    tk.Label(r4, text="靈敏度", bg=T.CARD, font=T.font(9)).pack(side="left")
    pg.dirt_sens_var = tk.DoubleVar(value=10.0 - float(pg.st.get("dirt_k") or DT.DEFAULTS["k"]))
    ttk.Scale(r4, from_=2, to=8, variable=pg.dirt_sens_var,
              command=lambda v: pg.st.__setitem__("dirt_k", round(10.0 - float(v), 2))).pack(
        side="left", fill="x", expand=True, padx=6)
    pg._hint(f, "自動找：每個地方和附近的顏色比，一小塊不一樣的 = 髒東西（基板上的髒點、flake 上的氣泡都找得到）。"
                "也可以自己點一下標、描外框，或把照片加進第 2 步再找。勾掉「顯示」只是藏起來，繞線、contact 還是會避開。")
    pg.dirt_lab = fit_label(tk.Label(f, text=summary(pg), bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                     justify="left"), 14)
    pg.dirt_lab.pack(fill="x", pady=(2, 0))


# ============================================================================ 沿長邊排 contact
def comb_flake(pg):
    """要排 contact 的 flake：選著的那片（任何用途，例如 TaS2），沒選 = 目標 flake。"""
    sel = getattr(pg, "sel", None)
    if sel and sel[0] == "flake":
        f = pg.flake(sel[1])
        if f is not None:
            return f
    return pg.target_flake()


def place_comb(pg, sides=None, snap=True):
    f = comb_flake(pg)
    if f is None:
        pg.app.status("先描好要接 contact 的 flake（第 3 步），或在畫布上選它", "warn")
        return []
    na = pg.new_array_params()
    pg._save_new_array()
    if sides is None:
        var = getattr(pg, "comb_side_var", None)
        sides = next((k for k, v in SIDES.items() if var is not None and v == var.get()), pg.st.get("comb_side") or "one")
    pg.st["comb_side"] = sides
    must, soft = obstacles(pg)
    fp = np.asarray(f["pts"], float)
    fb = geom.bbox(fp)
    near = [q for q in must + soft if _box_near(geom.bbox(q), fb, 5.0)]
    ly = pg.new_layer() or pg._electrode_layer()
    r = min(float(na.get("r", 0.0)), float(na["w"]) / 2)
    arrs, info = E.comb(fp, na["n"], na["w"], na["s"], float(pg.st.get("comb_overhang") or 1.0), sides, ly, r,
                        flip=bool(pg.st.get("comb_flip")), avoid=near)
    if not arrs:
        pg.app.status("這片 flake 量不出長邊", "warn")
        return []
    if snap:
        pg.snapshot()
    for a in arrs:
        a["flake"] = f["id"]
        pg.d["arrays"].append(a)
    pg.multi = [a["id"] for a in arrs]
    pg.sel = ("array", arrs[0]["id"])
    pg.fill_props()
    pg.changed()
    msg = (f"沿 {f.get('name', 'flake')} 的長邊（{info['angle']:.1f}°、長 {info['length']:.1f} µm、寬 {info['width']:.1f} µm）"
           f"排了 {na['n']} 條 contact")
    if info.get("shift"):
        msg += f"；為了避開髒東西整排移了 {info['shift']:+.2f} µm"
    if info.get("hits"):
        msg += f"；還有 {info['hits']} 條壓到髒東西（自己拖開）"
    if not info.get("fit"):
        msg += "；排不下（比 flake 長）：數量或間距調小"
    pg.app.status(msg + "。再按一次「⇅ 換邊」可以換出線的那一邊；Ctrl+Z 復原",
                  "warn" if (info.get("hits") or not info.get("fit")) else "ok")
    if pg.new_layer() is None:
        pg.app.root.after_idle(lambda: pg.ask_layer([("array", a["id"]) for a in arrs], "contact", electrode_first=True))
    return arrs


def pair_flakes(pg):
    """要一起接 contact 的兩片：所有「目標」flake（graphene、TaS2 都標成目標）；只有一片目標 → 加上選著的那片。"""
    tg = [f for f in pg.d.get("flakes", []) if f.get("role") == "target"]
    sel = getattr(pg, "sel", None)
    first = None
    if sel and sel[0] == "flake":                      # 選著的那片優先
        f = pg.flake(sel[1])
        if f is not None and f.get("role") != "other":
            first = f
    if first is None and tg:
        first = tg[0]
    if first is None:
        return []
    nm = str(first.get("name", "")).lower()
    # 第二片：不同材料的目標 flake（同材料的多片，用後面那片）
    second = next((f for f in tg if f["id"] != first["id"] and str(f.get("name", "")).lower() != nm), None)
    if second is None:
        second = next((f for f in reversed(tg) if f["id"] != first["id"]), None)
    return [first] + ([second] if second is not None else [])


def exposure_layers(pg):
    """第 1、第 2 次曝光各用哪一層：曝光設定裡有的照設定；不夠就從圖層表的電極層補（11/11 → 第 1 次、10/10 → 第 2 次…）。"""
    ex = fab(pg)["exposures"]
    els = pg.layers.electrode_layers()
    by_exp = {}
    for e in els:
        k = FR.layer_key(e["layer"], e["datatype"])
        if k in ex:
            by_exp.setdefault(int(ex[k]), e)
    out = [by_exp.get(1), by_exp.get(2)]
    pref = [(11, 11), (10, 10), (12, 12)]
    rest = sorted(els, key=lambda e: pref.index((e["layer"], e["datatype"])) if (e["layer"], e["datatype"]) in pref else 99)
    for i in range(2):
        if out[i] is None:
            out[i] = next((e for e in rest if e not in out), None)
    return [None if e is None else [int(e["layer"]), int(e["datatype"]), e.get("name", "")] for e in out]


def place_pair(pg, gap=None):
    """v0.49：兩片（例如 graphene、TaS2）的 contact 一次排好：各自沿長邊、只排在沒有和另一片重疊的地方（離另一片 gap µm），
    第一片放第 1 次曝光的層、第二片放第 2 次曝光的層（曝光設定也一起設好）。"""
    fl = pair_flakes(pg)
    if len(fl) < 2:
        pg.app.status("要兩片：把 graphene、TaS2 都標成「目標 flake」，或選著第二片再按", "warn")
        return []
    lys = exposure_layers(pg)
    if lys[0] is None or lys[1] is None or lys[0][:2] == lys[1][:2]:
        pg.app.status("圖層表裡要有兩層電極（例如 LC 11/11、lc 10/10）：▤ 圖層表… 加一層", "warn")
        return []
    from ..layout import boolean as B
    from ..layout import router as R_
    gap = float(pg.st.get("pair_gap") or 1.0) if gap is None else float(gap)
    na = pg.new_array_params()
    pg._save_new_array()
    r = min(float(na.get("r", 0.0)), float(na["w"]) / 2)
    must, soft = obstacles(pg)
    sides = pg.st.get("comb_side") or "one"
    pg.snapshot()
    made, msgs = [], []
    for f, other, ly in ((fl[0], fl[1], lys[0]), (fl[1], fl[0], lys[1])):
        fp = np.asarray(f["pts"], float)
        op = np.asarray(other["pts"], float)
        piece = fp
        try:
            grown = R_.inflate(op, gap)
            parts = [np.asarray(q, float) for q in B.subtract([fp], [grown]) if len(q) >= 3]
            if parts:
                piece = max(parts, key=lambda q: abs(geom.area(q)))
        except Exception:                                  # noqa: BLE001 - 切不出來就用整片（之後自己調）
            piece = fp
        avoid = [q for q in must + soft if _box_near(geom.bbox(q), geom.bbox(fp), 5.0)] + [op]
        arrs, info = E.comb(piece, na["n"], na["w"], na["s"], float(pg.st.get("comb_overhang") or 1.0), sides, ly, r,
                            avoid=avoid)
        for a in arrs:
            a["flake"] = f["id"]
            pg.d["arrays"].append(a)
            made.append(a)
        msgs.append(f"{f.get('name', 'flake')} → {ly[2] or ''} {ly[0]}/{ly[1]}"
                    + (f"（{info['hits']} 條還碰到另一片 / 髒東西）" if info.get("hits") else ""))
    ex = fab(pg)["exposures"]
    ex[FR.layer_key(lys[0][0], lys[0][1])] = 1
    ex[FR.layer_key(lys[1][0], lys[1][1])] = 2
    pg._fab_sig = None
    pg.multi = [a["id"] for a in made]
    pg.sel = ("array", made[0]["id"]) if made else None
    pg.fill_props()
    pg.changed()
    pg.app.status("兩片的 contact 排好了：" + "；".join(msgs) + f"。只排在離另一片 {gap:g} µm 以外的地方；Ctrl+Z 復原",
                  "warn" if any("還碰到" in m for m in msgs) else "ok")
    return made


def material_gaps(pg, a):
    """v0.49：這組每條 contact 離「別片材料」（目標、上下層裡不是它接的那片）多近 → [(距離, 名稱)]（每條一個；沒有別片 = None）。"""
    own = pg.flake_of_array(a)
    others = [f for f in pg.d.get("flakes", []) if f.get("role") in ("target", "stack")
              and (own is None or f["id"] != own["id"]) and str(f.get("name", "")).lower() != "hbn"]
    if not others:
        return None
    out = []
    for i in range(a["n"]):
        cp = E.contact_poly(a, i)
        best = None
        for f in others:
            q = np.asarray(f["pts"], float)
            dd = 0.0 if geom.poly_dist(cp, q) <= 1e-9 else geom.poly_dist(cp, q)
            if best is None or dd < best[0]:
                best = (dd, f.get("name", "flake"))
        out.append(best)
    return out


def gap_text(pg, a):
    gs = material_gaps(pg, a)
    if not gs:
        return ""
    k = min(range(len(gs)), key=lambda i: gs[i][0])
    d, nm = gs[k]
    if d <= 1e-9:
        return f"第 {k + 1} 條碰到 {nm}（另一片材料）"
    return f"離另一片材料最近：第 {k + 1} 條離 {nm} {d:.2f} µm"


def flip_comb(pg):
    """選著的「沿長邊」contact 換到另一邊出線（刪掉重排）。"""
    pg.st["comb_flip"] = not bool(pg.st.get("comb_flip"))
    sel = [a for a in pg.selected_arrays() if a.get("group") == "沿長邊"]
    if not sel:
        pg.app.status("出線的那一邊換好了：下次「⟂ 沿長邊排」會排在另一邊", "ok")
        return []
    pg.snapshot()
    ids = {a["id"] for a in sel}
    pg.d["arrays"] = [a for a in pg.d["arrays"] if a["id"] not in ids]
    for k in [k for k in pg.d["leads"] if str(k).split(":")[0] in ids]:
        pg.d["leads"].pop(k, None)
    pg.sel = None
    target = next((pg.flake(fid) for fid in [sel[0].get("flake")] if fid), None)
    if target is not None:
        pg.sel = ("flake", target["id"])
    out = place_comb(pg, snap=False)                     # 上面記過一次復原：換邊 = 一步
    return out


def _box_near(a, b, pad):
    return not (a[0] - pad > b[2] or b[0] - pad > a[2] or a[1] - pad > b[3] or b[1] - pad > a[3])


def build_comb_row(pg, f):
    r = WrapRow(f, bg=T.CARD, padx=4)
    r.pack(fill="x", pady=(4, 0))
    r.add(ttk.Button(r, text="⟂ 沿長邊排", style=f"{KEY}.Accent.TButton", command=lambda: place_comb(pg)))
    pg.comb_side_var = tk.StringVar(value=SIDES.get(pg.st.get("comb_side") or "one", SIDES["one"]))
    cb = ttk.Combobox(r, textvariable=pg.comb_side_var, values=list(SIDES.values()), state="readonly", width=12)
    cb.bind("<<ComboboxSelected>>", lambda e: pg.st.__setitem__(
        "comb_side", next(k for k, v in SIDES.items() if v == pg.comb_side_var.get())))
    r.add(cb)
    r.add(ttk.Button(r, text="⇅ 換邊", style=f"{KEY}.Small.TButton", command=lambda: flip_comb(pg)))
    r.add(ttk.Button(r, text="⟂ 兩片一起排", style=f"{KEY}.Ghost.TButton", command=lambda: place_pair(pg)))
    pg._hint(f, "⟂：選一片 flake（沒選 = 目標 flake），自動找長邊、上面的數量 / 寬 / 間距排一排，每條橫跨 flake（兩邊各超出 1 µm），"
                "自動避開髒東西、末端圓角。TaS2 這種第二片：先選它、「新增到」選第二次曝光的那一層再按。"
                "「⟂ 兩片一起排」：兩片（都標成目標 flake）各自排好，只排在沒和另一片重疊的地方，自動放到第 1、第 2 次曝光的層。")


# ============================================================================ 製程規則
def fab(pg):
    f = pg.d.get("fab")
    if not isinstance(f, dict):
        f = copy.deepcopy(FR.DEFAULTS)
        pg.d["fab"] = f
    for k, v in FR.DEFAULTS.items():
        f.setdefault(k, copy.deepcopy(v))
    return f


def used_layers(pg):
    keys = []
    for a in pg.d.get("arrays", []):
        ly = a.get("layer") or [11, 11]
        keys.append((int(ly[0]), int(ly[1])))
    for g in pg.d.get("free", []):
        ly = g.get("layer") or [11, 11]
        keys.append((int(ly[0]), int(ly[1])))
    out = []
    for k in keys:
        if k not in out:
            out.append(k)
    return out


def markers(pg):
    """範本裡小的形狀（marker）。"""
    out = []
    for s, b in pg.placed():
        if s.tag != "template" or not s.closed:
            continue
        if max(b[2] - b[0], b[3] - b[1]) <= 100:
            out.append(np.asarray(s.pts, float))
    return out


def check_inputs(pg):
    """規則檢查要的東西（主執行緒準備好，背景可以直接用）。"""
    fp = FR.fab_params(pg.d)
    must, soft = obstacles(pg)
    return {"markers": markers(pg), "dirt": must + soft, "exposures": dict(fp["exposures"]),
            "zone": FR.sample_zone(pg.d.get("flakes", []), fp["zone"]), "outer_space": fp["outer_space"],
            "allow": [list(p) for p in fp["allow_touch"]]}


def check_d(d, tips, inp):
    """背景可以用：設計 + check_inputs() → 問題清單。"""
    shapes = P.electrode_shapes(d, tips)
    names = {}
    for s in shapes:
        m = s.meta or {}
        names[id(s)] = (f"電極 {str(m.get('array', ''))[-4:]}-{m.get('i', 0) + 1}" if "array" in m else "自己畫的形狀")
    return FR.check(shapes, names, inp["markers"], inp["dirt"], inp["exposures"], inp["zone"], inp["outer_space"],
                    inp.get("allow"))


def check(pg):
    return check_d(pg.d, pg.tips, check_inputs(pg))


def set_exposure(pg, key, val):
    ex = fab(pg)["exposures"]
    try:
        v = int(str(val).strip())
    except (TypeError, ValueError):
        v = None
    if v is None or v <= 0:
        if key in ex:
            ex.pop(key)
            pg.changed(redraw=False)
        return None
    if ex.get(key) != v:
        ex[key] = v
        pg.changed(redraw=False)
    return v


def set_number(pg, k, val):
    try:
        x = float(str(val).strip())
    except (TypeError, ValueError):
        return False
    if x < 0:
        return False
    f = fab(pg)
    if abs(float(f.get(k, -1)) - x) > 1e-9:
        f[k] = x
        if k == "outer_space":                             # 建議路線的引線間距跟著（外圍最小間距）
            try:
                pg.route_params["gap"] = max(x, 0.1)
            except Exception:                              # noqa: BLE001
                pass
        pg.changed(redraw=False)
    return True


def build_fab_section(pg, f):
    pg._sec(f, "曝光與間距")
    pg.fab_box = tk.Frame(f, bg=T.CARD)
    pg.fab_box.pack(fill="x")
    fill_fab(pg)
    g = tk.Frame(f, bg=T.CARD)
    g.pack(fill="x", pady=(4, 0))
    fp = FR.fab_params(pg.d)
    pg.fab_vars = {}
    for i, (k, t) in enumerate((("outer_space", "外圍最小間距 µm"), ("zone", "樣品周圍 µm"))):
        tk.Label(g, text=t, bg=T.CARD, font=T.font(9)).grid(row=i, column=0, sticky="w")
        v = tk.StringVar(value=f"{fp[k]:g}")
        e = ttk.Entry(g, textvariable=v, width=6)
        e.grid(row=i, column=1, padx=3, sticky="w")
        e.bind("<FocusOut>", lambda ev, k=k, v=v: set_number(pg, k, v.get()))
        e.bind("<Return>", lambda ev, k=k, v=v: set_number(pg, k, v.get()))
        pg.fab_vars[k] = v
    r = WrapRow(f, bg=T.CARD, padx=4)
    r.pack(fill="x", pady=(4, 0))
    r.add(ttk.Button(r, text="⌕ 檢查製程規則", style=f"{KEY}.Ghost.TButton", command=lambda: show_check(pg)))
    from . import flake_modes as FMo                          # v0.50：換圖層時設的「故意連在一起」
    r.add(ttk.Button(r, text="✕ 取消故意連在一起", style=f"{KEY}.Small.TButton", command=lambda: FMo.clear_allowed(pg)))
    pg._hint(f, "不同次曝光（鍍不同金屬）碰在一起 = short；同一次曝光在「樣品周圍」以外要 ≥ 外圍最小間距（lift-off 才不會黏在一起），"
                "樣品正上方照你自己判斷。marker 可以壓（最後手段），但一個 marker 只能被一根壓到。")
    pg.fab_lab = fit_label(tk.Label(f, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 14)
    pg.fab_lab.pack(fill="x", pady=(2, 0))


def fill_fab(pg):
    box = getattr(pg, "fab_box", None)
    if box is None:
        return
    keys = used_layers(pg)
    sig = tuple(keys)
    if getattr(pg, "_fab_sig", None) == sig and box.winfo_children():
        return
    pg._fab_sig = sig
    for w in box.winfo_children():
        w.destroy()
    if not keys:
        tk.Label(box, text="放了 contact 之後，這裡設定每一層是第幾次曝光", bg=T.CARD, fg=T.MUTED, font=T.font(9),
                 anchor="w").pack(fill="x")
        return
    ex = fab(pg)["exposures"]
    tk.Label(box, text="第幾次曝光（不同層預設 = 不同次）", bg=T.CARD, fg=T.TEXT, font=T.font(9, "bold"),
             anchor="w").pack(fill="x")
    row = WrapRow(box, bg=T.CARD, padx=8)
    row.pack(fill="x")
    pg.exp_vars = {}
    for ly, dt in keys:
        key = FR.layer_key(ly, dt)
        e = pg.layers.find(ly, dt) or {}
        cell = tk.Frame(row, bg=T.CARD)
        tk.Label(cell, text=f"{e.get('name') or ''} {ly}/{dt}".strip(), bg=T.CARD, font=T.font(9)).pack(side="left")
        if key not in ex:
            ex[key] = max([int(x) for x in ex.values() if str(x).isdigit()] or [0]) + 1
        v = tk.StringVar(value=str(ex[key]))
        sp = ttk.Spinbox(cell, from_=1, to=9, width=3, textvariable=v,
                         command=lambda key=key, v=v: set_exposure(pg, key, v.get()))
        sp.pack(side="left", padx=(3, 0))
        sp.bind("<FocusOut>", lambda ev, key=key, v=v: set_exposure(pg, key, v.get()))
        sp.bind("<Return>", lambda ev, key=key, v=v: set_exposure(pg, key, v.get()))
        pg.exp_vars[key] = v
        row.add(cell)


def show_check(pg):
    issues = check(pg)
    ne = sum(1 for i in issues if i["level"] == "error")
    lab = getattr(pg, "fab_lab", None)
    txt = ("製程規則：沒有問題 ✓" if not issues else f"製程規則：{ne} 個錯誤、{len(issues) - ne} 個提醒（畫布上 ✕）")
    if lab is not None:
        lab.configure(text=txt, fg=T.SUCCESS if not issues else (T.ERROR if ne else T.WARNING))
    pg._live_issues = issues
    pg.canvas.redraw_soon()
    try:
        from .flake_more import fill_issue_list
        st = pg.st.get("live_drc")
        pg.st["live_drc"] = True
        fill_issue_list(pg)
        pg.st["live_drc"] = st
    except Exception:                                      # noqa: BLE001
        pass
    pg.app.status(txt, "ok" if not issues else ("warn"))
    return issues


# ============================================================================ 參考圖（不用對位，放旁邊看）
class ReferenceViewer(tk.Toplevel):
    """v0.49：另一顆做好的樣品照片（或任何圖）放旁邊看：滾輪縮放、拖曳移動、雙擊回整張、可以釘在最上面。不用對位。"""

    def __init__(self, pg, path=None):
        super().__init__(pg.app.root)
        from .widgets import fit_window
        from .zoom import ZoomImage
        self.pg = pg
        self.title("參考圖")
        self.configure(bg=T.CARD, padx=8, pady=6)
        fit_window(self, T.px(560), T.px(460), T.px_min(320), T.px_min(260))
        self.minsize(T.px_min(320), T.px_min(260))
        bar = WrapRow(self, bg=T.CARD, padx=4)
        bar.pack(side="top", fill="x")
        from . import filehints as FH
        bar.add(FH.attach(ttk.Button(bar, text="⇱ 換一張…", style=f"{KEY}.Small.TButton", command=self.pick), "om_photo"))
        self.top_var = tk.BooleanVar(value=bool(pg.st.get("ref_topmost", True)))
        bar.add(ttk.Checkbutton(bar, text="釘在最上面", variable=self.top_var, style=f"{KEY}.TCheckbutton",
                                command=self._topmost))
        bar.add(ttk.Button(bar, text="⤢ 整張", style=f"{KEY}.Small.TButton", command=lambda: self.view.fit()))
        bar.add(ttk.Button(bar, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy))
        self.lab = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6)
        self.lab.pack(side="bottom", fill="x")
        self.view = ZoomImage(self, bg=T.CANVAS)
        self.view.pack(fill="both", expand=True, pady=(4, 0))
        self._topmost()
        self.path = None
        p = path or pg.st.get("ref_image")
        if p:
            self.load(p)
        else:
            self.lab.configure(text="按「⇱ 換一張…」選一張照片（例如另一顆做好的樣品）；滾輪縮放、拖曳移動、雙擊回整張")

    def _topmost(self):
        on = bool(self.top_var.get())
        self.pg.st["ref_topmost"] = on
        try:
            self.attributes("-topmost", on)
        except tk.TclError:
            pass

    def pick(self):
        from . import filehints as FH
        p = FH.ask_open("om_photo", self, "參考圖（不用對位，放旁邊看）", multiple=False)
        if p:
            self.load(p)
        return p

    @staticmethod
    def _read(path):
        from PIL import Image
        with Image.open(path) as im:
            im.load()
            im = im.convert("RGB")
            if max(im.size) > 3000:                        # 舊電腦：太大的先縮
                f = 3000 / max(im.size)
                im = im.resize((max(1, int(im.width * f)), max(1, int(im.height * f))), Image.BOX)
            return im.copy()

    def load(self, path, sync=False):
        """讀圖在背景做（大照片不會卡住畫面）；sync = 直接讀（自我測試）。"""
        if sync:
            try:
                img = self._read(path)
            except (OSError, ValueError) as e:
                return self._shown(path, None, str(e))
            return self._shown(path, img, None)
        self.lab.configure(text="讀圖中…", fg=T.MUTED)
        app = self.pg.app

        def work():
            try:
                img, err = self._read(path), None
            except (OSError, ValueError) as e:
                img, err = None, str(e)
            app.post(("call", lambda: self._shown(path, img, err)))
        app.submit(work)
        return True

    def _shown(self, path, img, err):
        import os
        try:
            if not self.winfo_exists():
                return False
        except tk.TclError:
            return False
        if err is not None or img is None:
            self.lab.configure(text=f"讀不到這張圖：{err}", fg=T.WARNING)
            return False
        self.path = path
        self.pg.st["ref_image"] = path
        self.view.set_image(img)
        self.title(f"參考圖 — {os.path.basename(path)}")
        self.lab.configure(text=f"{os.path.basename(path)}（{img.width} × {img.height}）：滾輪縮放、拖曳移動、雙擊回整張",
                           fg=T.MUTED)
        return True


def open_reference(pg, path=None):
    d = getattr(pg, "_ref_dlg", None)
    try:
        if d is not None and d.winfo_exists():
            d.lift()
            if path:
                d.load(path)
            return d
    except tk.TclError:
        pass
    pg._ref_dlg = ReferenceViewer(pg, path)
    return pg._ref_dlg
