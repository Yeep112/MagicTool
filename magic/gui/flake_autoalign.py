"""Flake 第 2 步：⊛ 自動對位（這張 / 全部倍率）、◎ 用所有 marker 精修、下一個可能 ▸、點照片時自動帶入座標。

計算在背景執行緒（app.submit）：讀照片（縮到最長邊 MAX_SIDE）、比對設計圖 / 照片之間配準、marker 精修；
結果回到主執行緒（app.post）才改設計檔、畫面。演算法在 layout/autoalign.py。
"""
from __future__ import annotations

import math

import numpy as np

from ..layout import autoalign as AA
from ..layout.affine import Affine

MAX_SIDE = 1600                  # 比對時照片縮到最長邊幾 pixel（夠準、舊電腦也跑得動）
SCALE_MEMORY = 12                # 記住幾組「照片大小 → µm/pixel」


def _load(path):
    """背景讀照片 → (縮小的 RGB 陣列, 縮放倍數 f（縮小的 pixel = 原 pixel × f）, 原尺寸 (W, H))。"""
    from PIL import Image
    with Image.open(path) as im:
        im.load()
        im = im.convert("RGB")
        W, H = im.size
        f = min(1.0, MAX_SIDE / max(W, H))
        if f < 1.0:
            im = im.resize((max(1, round(W * f)), max(1, round(H * f))), Image.BOX)
        return np.asarray(im), f, (W, H)


def to_full(aff, f):
    """縮小照片的 pixel → µm 的轉換，改成原尺寸 pixel → µm。"""
    return Affine(np.c_[aff.M[:, :2] * f, aff.M[:, 2]])


def to_small(aff, f):
    return Affine(np.c_[aff.M[:, :2] / f, aff.M[:, 2]])


class AutoAligner:
    def __init__(self, page):
        self.page = page
        self.app = page.app
        self.busy = False
        self.cands = []                 # 目前這張照片的其他可能（design_match 的結果，已經換成原尺寸）
        self.cand_i = 0
        self.cand_photo = None
        self.last = None                # 最近一次的結果（自我測試看）

    # ------------------------------------------------------------------ 設計圖的資料（主執行緒算好再交給背景）
    def design(self):
        pg = self.page
        polys = [np.asarray(s.pts, float) for s, _ in pg.placed()
                 if getattr(s, "tag", "template") == "template"]      # 視野框（field）只是外框，不是金色的東西
        if not polys:
            return None
        bb = AA._bbox(polys)
        pos = pg.d["template"].get("pos")
        center = (float(pos[0]), float(pos[1])) if pos else ((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
        size = max(bb[2] - bb[0], bb[3] - bb[1])
        radius = float(min(3000.0, max(150.0, 0.6 * size)))
        return {"polys": polys, "center": center, "radius": radius, "marks": AA.design_marks(polys, max_size=0.4 * size)}

    def scale_hints(self, size):
        """同樣大小的照片以前對到的 µm/pixel（同一台顯微鏡、同一個倍率）。"""
        mem = self.page.st.get("om_scales") or []
        return [m["um"] for m in mem if m.get("w") == size[0] and m.get("h") == size[1] and m.get("um")]

    def remember(self, size, aff):
        um = float(math.sqrt(abs(np.linalg.det(aff.M[:, :2]))))
        mem = [m for m in (self.page.st.get("om_scales") or [])
               if not (m.get("w") == size[0] and m.get("h") == size[1] and abs(math.log(m["um"] / um)) < 0.08)]
        mem.append({"w": size[0], "h": size[1], "um": round(um, 6)})
        self.page.st["om_scales"] = mem[-SCALE_MEMORY:]

    # ------------------------------------------------------------------ 這一張
    def run_one(self, on_done=None):
        pg = self.page
        ph = pg.photo()
        if ph is None:
            self.app.status("先開一張 OM 照片", "warn")
            return False
        des = self.design()
        if des is None:
            self.app.status("先在第 1 步選範本（DXF / GDS）：自動對位要用範本上的 marker 形狀", "warn")
            return False
        if self.busy:
            return False
        self.busy = True
        pg.auto_status("⊛ 自動對位中…（找照片裡的 marker、和設計圖比對形狀）", "busy")
        path, pid = ph["path"], ph["id"]
        app = self.app
        refs = self.ref_photos(ph)                   # v0.53：別張已經對好的照片（v0.54：每一張都試，取最好的）

        def work():
            try:
                res = self._match(path, des)
                reg = self._register_refs(path, refs, des)
                if reg is not None:                  # 照片配準：用 flake、髒點這些紋理，不會被格子狀的 marker 騙
                    res.setdefault("size", reg["size"])
                    res["ok"] = True
                    res["cands"] = [reg] + [c for c in (res.get("cands") or [])]
                elif refs and not res.get("ok"):     # 兩種都失敗：說清楚和哪幾張比過
                    names = "、".join(r[2] for r in refs)
                    res["note"] = ((res.get("note") or "自動對位失敗") +
                                   f"；也和已經對好的 {len(refs)} 張照片（{names}）比過，都配不上"
                                   "（倍率差超過 10 倍、或拍的不是同一個地方）。可以按「⊙ 全部照片一鍵對位」，或用下面的三點手動對位"
                                   "（「從對好的照片」：在對好的照片上點同一個特徵）")
            except Exception as e:                   # 讀不了照片之類
                res = {"ok": False, "note": f"自動對位失敗：{e}"}
            app.post(("call", lambda: self._done_one(pid, res, on_done)))
        app.submit(work)
        return True

    def ref_photos(self, ph, limit=6):
        """已經對好的其他照片 → [(路徑, 原尺寸的轉換, 名稱)]，µm/pixel 小的（倍率高）先。
        v0.54：以前只試倍率最高的 2 張：低倍率的照片（例如整個晶片）和它們差太多倍就對不上，
        明明還有一張倍率接近的已經對好了。現在每一張都試（最多 limit 張），取分數最好的。"""
        import os
        out = []
        for p in self.page.d["photos"]:
            if p["id"] == ph["id"] or not p.get("affine") or weak_align(p) or not os.path.isfile(p.get("path", "")):
                continue
            aff = P_aff(p)
            out.append((float(math.sqrt(abs(np.linalg.det(aff.M[:, :2])))), p["path"], aff, p["name"]))
        out.sort(key=lambda t: t[0])
        return [(pth, aff, nm) for _, pth, aff, nm in out[:limit]]

    def _register_refs(self, path, refs, des, min_score=0.5, good=0.8):
        """這張照片和已經對好的照片配準（不同倍率的同一個地方）→ 候選 dict 或 None（配不上）。
        每一張參考都試，取分數最高的（分數 ≥ good 就不用再試後面的）。"""
        if not refs:
            return None
        img, f, size = _load(path)
        sb = AA.scalebar(img)
        best = None
        for rpath, raff, rname in refs:
            try:
                rimg, rf, _ = _load(rpath)
                r = AA.register_any(rimg, img, AA.scalebar(rimg), sb)
            except Exception:                                       # noqa: BLE001 - 參考照片讀不了：換下一張
                continue
            if not r.get("ok") or r["score"] < min_score:
                continue
            if best is None or r["score"] > best[0]["score"]:
                best = (r, rf, raff, rname)
            if r["score"] >= good:
                break
        if best is None:
            return None
        r, rf, raff, rname = best
        aff_s = AA.compose(to_small(raff, rf), r["M"])          # 這張縮小的 pixel → µm
        out = {"aff": to_full(aff_s, f), "score": float(r["score"]), "n": 0, "rms": float("nan"), "pairs": [],
               "method": "照片配準", "ref": rname, "size": size}
        try:
            rr = AA.refine(img, aff_s, des["marks"], sb=sb)
            um = math.sqrt(abs(np.linalg.det(aff_s.M[:, :2])))
            if rr["ok"] and rr["n"] >= 3 and rr["rms"] < 3 * um:     # 這張自己的 marker 再精修
                out.update(aff=to_full(rr["aff"], f), n=rr["n"], rms=rr["rms"], method="照片配準 + marker 精修",
                           pairs=[([p[0] / f, p[1] / f], q) for p, q in rr["pairs"]])
        except Exception:                                       # noqa: BLE001 - 精修失敗就用配準的結果
            pass
        return out

    def _match(self, path, des, hints=None):
        img, f, size = _load(path)
        sb = AA.scalebar(img)
        hints = hints if hints is not None else []
        out = {"ok": False, "size": size, "f": f, "cands": [], "note": ""}
        cands = []
        if hints:                                        # 先試記得的倍率附近（快）
            sc = [h * k / f for h in hints for k in np.exp(np.linspace(-0.08, 0.08, 5))]
            cands = AA.design_match(img, des["polys"], des["center"], des["radius"], scales=sc, sb=sb, top=6)
        if not cands or cands[0]["score"] < 0.45:
            more = AA.design_match(img, des["polys"], des["center"], des["radius"], sb=sb, top=6)
            cands = sorted(cands + more, key=lambda c: -c["score"])[:6]
        if not cands or cands[0]["score"] < 0.3:
            for rot in (90, 180, 270):                   # 照片轉了 90°？
                more = AA.design_match(img, des["polys"], des["center"], des["radius"], rots=(rot,), sb=sb, top=3)
                cands = sorted(cands + more, key=lambda c: -c["score"])[:6]
        if not cands:
            out["note"] = ("照片裡找不到金色的 marker、引線或 pad" if AA.gold(img, sb).mean() < 1e-4 else
                           "和設計圖對不上：照片是不是在別的樣品位置？（第 1 步的「樣品位置」）")
            return out
        blobs = AA.photo_blobs(img, sb)
        results = []
        for c in cands[:4]:
            c2 = AA.design_refine_scale(img, des["polys"], c, sb=sb)
            r = AA.refine(img, c2["aff"], des["marks"], sb=sb, blobs=blobs)
            aff = r["aff"] if r["ok"] and r["n"] >= 3 else c2["aff"]
            results.append({"aff": to_full(aff, f), "score": c2["score"], "n": r["n"] if r["ok"] else 0,
                            "rms": r["rms"] if r["ok"] else float("nan"),
                            "pairs": [([p[0] / f, p[1] / f], q) for p, q in r["pairs"]] if r["ok"] else [],
                            "center": c2["center"]})
        # 排序：配到的 marker 多、形狀分數高的在前
        results.sort(key=lambda r: (-(r["n"] >= 3), -r["score"] - 0.02 * min(r["n"], 20)))
        out.update(ok=True, cands=results)
        return out

    def _done_one(self, pid, res, on_done=None):
        self.busy = False
        pg = self.page
        ph = next((p for p in pg.d["photos"] if p["id"] == pid), None)
        if ph is None:
            return
        self.last = res
        if not res.get("ok"):
            pg.auto_status("✗ " + (res.get("note") or "自動對位失敗"), "error")
            self.app.status(res.get("note") or "自動對位失敗", "warn")
            if on_done is None and hasattr(pg, "open_points"):    # 只對這一張：打開三點手動對位（一鍵全部的不打開）
                pg.open_points(True)
            if on_done:
                on_done(False)
            return
        self.cands, self.cand_i, self.cand_photo = res["cands"], 0, pid
        r0 = res["cands"][0]
        self.apply(ph, r0, res["size"], method=r0.get("method", "形狀比對"), ref=r0.get("ref"))
        if on_done:
            on_done(True)

    def next_candidate(self):
        """同一種 marker 排成格子時，換一格也對得上：切到下一個可能。"""
        pg = self.page
        ph = pg.photo()
        if ph is None or ph["id"] != self.cand_photo or len(self.cands) < 2:
            self.app.status("沒有其他可能了（先按 ⊛ 自動對位這張）", "warn")
            return None
        self.cand_i = (self.cand_i + 1) % len(self.cands)
        size = tuple(ph.get("size") or (0, 0))
        r = self.cands[self.cand_i]
        self.apply(ph, r, size, method=r.get("method", "形狀比對"), ref=r.get("ref"))
        return self.cand_i

    # ------------------------------------------------------------------ 套用到照片
    def apply(self, ph, r, size, method="形狀比對", ref=None):
        """結果寫進照片：轉換、三個對位點 + 檢查點（配到的 marker；沒有就由轉換推算），然後跑原本的檢查。"""
        pg = self.page
        pg.snapshot()
        aff = r["aff"]
        pts = AA.pick_points(r["pairs"]) if len(r.get("pairs") or []) >= 3 else []
        synth = not pts
        if synth:
            W, H = size if size and size[0] else (1000, 750)
            pts = AA.synth_points(aff, W, H)
        ph["points"] = [{"px": [round(float(p[0]), 2), round(float(p[1]), 2)],
                         "um": [round(float(q[0]), 3), round(float(q[1]), 3)]} for p, q in pts[:4]]
        while len(ph["points"]) < 4:
            ph["points"].append({"px": None, "um": None})
        ph["affine"] = aff.to_list()
        if size and size[0]:
            ph["size"] = [int(size[0]), int(size[1])]
        n = int(r.get("n") or 0)
        ph["auto"] = {"method": method, "n": n, "rms": None if not np.isfinite(r.get("rms", np.nan)) else
                      round(float(r["rms"]), 4), "ref": ref, "synth": synth, "score": round(float(r.get("score", 0)), 3),
                      # v0.26：每一對（照片上的中心 ↔ 設計圖的 marker）留著：畫誤差箭頭、排除、拖曳修正後重新擬合
                      "pairs": [{"px": [round(float(p[0]), 2), round(float(p[1]), 2)],
                                 "um": [round(float(q[0]), 3), round(float(q[1]), 3)], "on": True}
                                for p, q in (r.get("pairs") or [])]}
        n_out = pg.mk.auto_outliers(ph, ui=False)          # v0.27：離群的 marker 自動標灰（等你確認）
        if size and size[0]:
            self.remember(tuple(size), P_aff(ph))
        pg._fill_photos()
        pg._fill_points()
        pg._sync_photos()
        pg.changed()
        pg.zoom_photo()
        pg.auto_status(self.describe(ph) + (f"；自動排除 {n_out} 個離群的 marker（下面確認）" if n_out else ""), "ok")
        return ph

    def describe(self, ph):
        a = ph.get("auto") or {}
        um_px = float(math.sqrt(abs(np.linalg.det(np.asarray(ph["affine"], float)[:, :2]))))
        if a.get("n", 0) >= 3:
            txt = f"✓ 用 {a['n']} 個 marker 對好：誤差 {a['rms']:.3g} µm（{um_px:.4g} µm/pixel）"
        elif a.get("ref"):
            txt = f"✓ 從「{a['ref']}」接過來（照片配準 {a.get('score', 0):.2f}；這張沒有完整的 marker，三點是推算的；{um_px:.4g} µm/pixel）"
        else:
            txt = f"✓ 形狀對上了（分數 {a.get('score', 0):.2f}；{um_px:.4g} µm/pixel）：看照片和設計圖貼不貼合"
        if self.cand_photo == ph["id"] and len(self.cands) > 1:
            txt += f"　第 {self.cand_i + 1} / {len(self.cands)} 種可能"
        return txt

    # ------------------------------------------------------------------ 全部照片
    def run_all(self, on_done=None):
        pg = self.page
        photos = list(pg.d["photos"])
        if not photos:
            self.app.status("先開照片（可以一次選好幾個倍率）", "warn")
            return False
        des = self.design()
        if des is None:
            self.app.status("先在第 1 步選範本（DXF / GDS）", "warn")
            return False
        if self.busy:
            return False
        self.busy = True
        pg.auto_status(f"⊛ 全部照片對位中…（{len(photos)} 張：先找看得到 pad / marker 的那張，其他倍率一張接一張接上）", "busy")
        app = self.app
        # v0.53：只靠形狀比對、沒有配到 marker 的（格子狀的 marker 可能對錯格）不當參考，重新和別張照片配準
        jobs = [(p["id"], p["path"], p["name"], None if weak_align(p) else P_aff(p)) for p in photos]
        hints = {p["id"]: self.scale_hints(tuple(p.get("size") or (0, 0))) for p in photos}

        def prog(k, n):
            app.post(("call", lambda: pg.auto_status(f"⊛ 全部照片對位中…（{k} / {n} 張）", "busy")))

        def work():
            try:
                res = self._chain(jobs, des, hints, prog)
            except Exception as e:
                res = {"ok": False, "note": f"自動對位失敗：{e}"}
            app.post(("call", lambda: self._done_all(res, on_done)))
        app.submit(work)
        return True

    def _chain(self, jobs, des, hints, prog=None):
        loaded = [_load(path) for _, path, _, _ in jobs]
        imgs = [a for a, _, _ in loaded]
        sbs = [AA.scalebar(a) for a in imgs]
        anchors, results, notes = {}, {}, []
        for k, (pid, _, _, aff) in enumerate(jobs):          # 已經對好的照片直接當參考
            if aff is not None:
                anchors[k] = to_small(aff, loaded[k][1])
        if not anchors:
            # 看得到最多金色（pad、引線）的照片先對到設計圖
            order = sorted(range(len(jobs)), key=lambda k: -float(AA.gold(imgs[k], sbs[k]).mean()))
            for k in order[:3]:
                if prog:
                    prog(0, len(jobs))
                r = self._match(jobs[k][1], des, hints.get(jobs[k][0]))
                if r.get("ok") and (r["cands"][0]["n"] >= 3 or r["cands"][0]["score"] > 0.5):
                    best = r["cands"][0]
                    anchors[k] = to_small(best["aff"], loaded[k][1])
                    results[k] = dict(best, method="形狀比對", ref=None, size=loaded[k][2])
                    break
        if not anchors:
            return {"ok": False, "note": "沒有一張照片對得上設計圖：至少要有一張看得到 pad 或 marker（低倍率）"}
        blobs = [None] * len(imgs)

        def refine_fn(i, aff):
            if blobs[i] is None:
                blobs[i] = AA.photo_blobs(imgs[i], sbs[i])
            r = AA.refine(imgs[i], aff, des["marks"], sb=sbs[i], blobs=blobs[i])
            if r["ok"] and r["n"] >= 3 and r["rms"] < 3 * math.sqrt(abs(np.linalg.det(aff.M[:, :2]))):
                results[i] = {"aff": to_full(r["aff"], loaded[i][1]), "n": r["n"], "rms": r["rms"],
                              "pairs": [([p[0] / loaded[i][1], p[1] / loaded[i][1]], q) for p, q in r["pairs"]],
                              "score": 1.0, "method": "照片配準 + marker 精修", "size": loaded[i][2]}
                return r["aff"]
            return None
        order = sorted(range(len(jobs)), key=lambda k: jobs[k][2])          # 檔名（通常是拍照時間）
        done = AA.chain(imgs, anchors, sbs, order=order, refine_fn=refine_fn,
                        progress=lambda k, n: prog(k, n) if prog else None)
        for i, v in done.items():
            if i not in results:
                results[i] = {"aff": to_full(v["aff"], loaded[i][1]), "n": 0, "rms": float("nan"), "pairs": [],
                              "score": v["score"], "method": "照片配準", "size": loaded[i][2]}
            results[i]["ref"] = jobs[v["ref"]][2] if v.get("ref") is not None else None
        for k in range(len(jobs)):
            if k not in anchors and k not in results:
                notes.append(jobs[k][2])
        return {"ok": bool(results), "results": {jobs[k][0]: v for k, v in results.items()}, "missing": notes}

    def _done_all(self, res, on_done=None):
        self.busy = False
        pg = self.page
        self.last = res
        if not res.get("ok"):
            pg.auto_status("✗ " + (res.get("note") or "自動對位失敗"), "error")
            self.app.status(res.get("note") or "自動對位失敗", "warn")
            if on_done:
                on_done(False)
            return
        cur = pg.photo_i
        for i, ph in enumerate(pg.d["photos"]):
            r = res["results"].get(ph["id"])
            if r is None:
                continue
            pg.photo_i = i
            self.apply(ph, r, r.get("size"), method=r.get("method", "照片配準"), ref=r.get("ref"))
        pg.photo_i = cur
        pg._fill_photos()
        pg._fill_points()
        pg._sync_photos()
        n_ok = len(res["results"])
        miss = res.get("missing") or []
        msg = f"✓ {n_ok} 張照片對好了" + (f"；對不上：{'、'.join(miss)}（可以手動點三點）" if miss else "")
        pg.auto_status(msg, "ok" if not miss else "warn")
        self.app.status(msg + "；拉近時會自動看到最清楚的那張", "ok" if not miss else "warn")
        pg.zoom_sample()
        if on_done:
            on_done(True)

    # ------------------------------------------------------------------ 精修
    def refine_current(self, on_done=None):
        pg = self.page
        ph = pg.photo()
        if ph is None or not ph.get("affine"):
            self.app.status("先對位這張照片（自動或三點），再用所有 marker 精修", "warn")
            return False
        des = self.design()
        if des is None or self.busy:
            return False
        self.busy = True
        pg.auto_status("◎ 精修中…（照片裡每個完整的 marker 都拿來擬合）", "busy")
        path, pid, aff0 = ph["path"], ph["id"], Affine(ph["affine"])
        app = self.app

        def work():
            try:
                img, f, size = _load(path)
                sb = AA.scalebar(img)
                r = AA.refine(img, to_small(aff0, f), des["marks"], sb=sb)
                res = {"ok": r["ok"] and r["n"] >= 3, "note": r["note"] or "完整的 marker 少於 3 個，沒辦法精修",
                       "r": {"aff": to_full(r["aff"], f), "n": r["n"], "rms": r["rms"], "score": 1.0,
                             "pairs": [([p[0] / f, p[1] / f], q) for p, q in r["pairs"]], "res": r["res"]},
                       "size": size}
            except Exception as e:
                res = {"ok": False, "note": f"精修失敗：{e}"}
            app.post(("call", lambda: self._done_refine(pid, res, on_done)))
        app.submit(work)
        return True

    def _done_refine(self, pid, res, on_done=None):
        self.busy = False
        pg = self.page
        ph = next((p for p in pg.d["photos"] if p["id"] == pid), None)
        self.last = res
        if ph is None:
            return
        if not res.get("ok"):
            pg.auto_status("✗ " + res.get("note", "精修失敗"), "warn")
            if on_done:
                on_done(False)
            return
        self.apply(ph, res["r"], res["size"], method="marker 精修")
        worst = max(res["r"]["res"]) if res["r"]["res"] else 0
        pg.auto_status(self.describe(ph) + f"；最大 {worst:.3g} µm", "ok")
        if on_done:
            on_done(True)

    # ------------------------------------------------------------------ 點照片時自動帶入座標
    def predict_um(self, ph, px):
        """照片上點了一個 marker：已經有轉換（或已經有兩點）→ 設計圖上最近的 marker 中心（µm）；沒辦法就 None。"""
        aff = None
        if ph.get("affine"):
            aff = Affine(ph["affine"])
        else:
            pts = [p for p in ph.get("points", []) if p.get("px") and p.get("um")]
            if len(pts) >= 2:
                aff = AA.similarity([p["px"] for p in pts], [p["um"] for p in pts])
        if aff is None:
            return None
        q = aff(np.asarray(px, float))
        des_marks = self._marks_cache()
        if not des_marks:
            return None
        mc = np.array([m["c"] for m in des_marks])
        d = np.hypot(mc[:, 0] - q[0], mc[:, 1] - q[1])
        j = int(np.argmin(d))
        um_px = math.sqrt(abs(np.linalg.det(aff.M[:, :2])))
        if d[j] > max(15 * um_px, 6.0):
            return None
        return [round(float(mc[j][0]), 3), round(float(mc[j][1]), 3)]

    def _marks_cache(self):
        pg = self.page
        key = id(pg.placed())
        if getattr(self, "_mk_key", None) != key:
            des = self.design()
            self._mk = des["marks"] if des else []
            self._mk_key = key
        return self._mk


def weak_align(ph):
    """這張的對位不可靠：自動「形狀比對」而且沒有配到 3 個以上的 marker（同樣的 marker 排成格子時可能對錯格、倍率也可能錯）。"""
    a = ph.get("auto") or {}
    return bool(ph.get("affine")) and a.get("method") == "形狀比對" and int(a.get("n") or 0) < 3


def P_aff(ph):
    return Affine(ph["affine"]) if ph.get("affine") else None


# ---------------------------------------------------------------------------------------------- 全部照片找要避開的東西
def obstacles_all(page, on_done=None, min_um2=4.0):
    """每張對好的照片：顏色和基板不一樣的地方 → 外面的 flake（繞線要避開）。高倍率先做；
    低倍率找到的東西如果在高倍率照片的範圍裡就不要（高倍率看得比較清楚）。"""
    from scipy import ndimage

    from ..layout import flakes as FL
    from ..layout import geom
    from ..layout import project as P
    photos = [p for p in page.d["photos"] if p.get("affine")]
    if not photos:
        page.app.status("先對位照片（第 2 步）", "warn")
        return False
    jobs = []
    for ph in photos:
        aff = P.photo_affine(ph)
        jobs.append({"path": ph["path"], "aff": aff, "um_px": aff.info()["um_per_px_x"], "name": ph["name"],
                     "size": tuple(ph.get("size") or (0, 0))})
    jobs.sort(key=lambda j: j["um_px"])                       # 高倍率（µm/pixel 小）先
    excl_um = [np.asarray(f["pts"], float) for f in page.d["flakes"]]
    excl_um += [np.asarray(s.pts, float) for s, _ in page.placed() if s.tag == "template"]
    app = page.app
    # v0.27：順便量每一個的 OM 對比（有校正點就估厚度）：很薄的分級會降一級
    from .flake_avoid import contrast_of, estimate_t
    from .flake_find_ui import current_setup
    thin_mat, setup = page.av.thin_material(), current_setup(page)
    page.app.status(f"找要避開的東西中…（{len(jobs)} 張照片，在背景做）")
    btn = getattr(page, "others_all_btn", None)
    if btn is not None:
        btn.state(["disabled"])

    def work():
        found, covered = [], []
        from ..layout import om_thickness as OM
        cal = OM.load()
        try:
            for j in jobs:
                img, f, size = _load(j["path"])
                aff = to_small(j["aff"], f)
                inv = aff.inverse()
                mask = FL.rasterize([inv(p) for p in excl_um], img.shape)
                mask = ndimage.binary_dilation(mask, iterations=3)
                sb = AA.scalebar(img)
                if sb:
                    mask |= ~AA.overlay_mask(img.shape, sb)
                um_px = j["um_px"] / f
                min_px = max(12, int(min_um2 / max(um_px ** 2, 1e-9)))
                polys = FL.auto_flakes(img, min_area_px=min_px, exclude=mask)
                H, W = img.shape[:2]
                foot = aff(np.array([[0, 0], [W, 0], [W, H], [0, H]], float))
                for p in polys:
                    q = aff(np.asarray(p, float))
                    c = geom.centroid(q)
                    if any(geom.inside(fp, c[0], c[1]) for fp in covered):
                        continue
                    C = contrast_of(img, p)
                    found.append((q, j["name"], C, estimate_t(cal, thin_mat, C, setup)))
                covered.append(foot)
        except Exception as e:
            app.post(("call", lambda: _obstacles_done(page, None, str(e), on_done)))
            return
        app.post(("call", lambda: _obstacles_done(page, found, None, on_done)))
    app.submit(work)
    return True


def _obstacles_done(page, found, err, on_done):
    try:                                                   # v0.36：記住用哪些照片找過（繞線前不用再找）
        page.d["obstacle_scan"] = page.scan_sig()
    except Exception:                                      # noqa: BLE001
        pass
    btn = getattr(page, "others_all_btn", None)
    if btn is not None:
        try:
            btn.state(["!disabled"])
        except Exception:
            pass
    if err is not None:
        page.app.status(f"找不到要避開的東西：{err}", "error")
        if on_done:
            on_done([])
        return
    if not found:
        page.app.status("沒有找到要避開的東西", "ok")
        if on_done:
            on_done([])
        return
    page.snapshot()
    added = []
    for q, src, C, t in found:
        f = page.add_flake(q, role="other", source=f"auto:{src}")
        if f:
            if C is not None:
                f["om_C"] = C
            if t is not None:
                f["om_t"] = t
            added.append(f)
    page._fill_flakes()
    page.changed()
    page.app.status(f"標出 {len(added)} 個要避開的東西（紅色；每個地方用最清楚的照片找）；不要的選了按 Delete", "ok")
    if on_done:
        on_done(added)
