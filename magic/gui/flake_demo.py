"""Flake 頁「▶ 看範例」（v0.100）：沒有自己的設計檔、OM 照片也能看到這一頁從頭做到尾的樣子。

用合成的範本＋OM 照片（testdata.flake_scene），照真的流程一步一步做：放範本 → 對位 → 描 flake → 放電極 → 繞線。
每一步用的都是使用者按按鈕時跑的同一個函式，不是事先錄好的。做完停在「匯出」前，可以自己拖、改、匯出。
不留痕跡：使用者記住的範本、材料、容許度、圖層表都放回原本的，也不寫自動暫存（下次開軟體不會問要不要復原範例）。
"""
from __future__ import annotations

import copy
import os

from ..core import autosave
from ..core import settings as S

STEP_MS = 900            # 每一步停多久（看得到發生什麼事）
KEEP = ("template", "material", "wand_tol", "route")     # 範例會動到、做完要放回去的設定


def start(page, step_ms=STEP_MS, on_done=None, scene=None, sample=""):
    """→ True 開始了 / False 使用者不要（目前的設計還沒存）。
    scene：已經產生好的 flake_scene（一顆樣品從頭到尾的範例用它自己的）；sample：這份設計是哪一顆樣品的。"""
    from tkinter import messagebox
    if page.dirty and not messagebox.askyesno(
            "看範例", "目前的設計還沒存檔，看範例會把它換掉。要繼續嗎？", parent=page.app.root):
        return False
    app = page.app
    app.status("產生範例的設計圖和 OM 照片…")
    folder = os.path.join(str(S.data_dir()), "demo", "Flake")

    def work():                                          # 畫合成照片：在背景做
        from ..testdata import flake_scene
        try:
            sc = scene or flake_scene(folder)
        except Exception as e:                           # noqa: BLE001 - 例如磁碟滿了
            app.post(("call", lambda e=e: app.status(f"範例產生不了：{e}", "error")))
            return
        app.post(("call", lambda: _run(page, sc, step_ms, on_done, sample)))
    app.submit(work)
    return True


def _steps(page, sc, say):
    """一步一步做（產生器：每 yield 一次停一下；yield 一個函式 = 在背景算完再把結果送回來）。"""
    page.show_step(0)
    page.load_template(sc["template"], quiet=True)
    page.set_sample_pos(*sc["pos"])
    page.zoom_all()
    say("1 版圖：設計檔（marker、pad、外圍引線）放到樣品在晶片上的位置")
    yield
    page.show_step(1)
    page.add_photo(sc["photo"])
    say("2 對位：打開 OM 照片")
    yield
    for i, (px, um) in enumerate(sc["markers"][:4]):
        page.set_point(i, px, um)
    page.solve_alignment()
    page.zoom_photo()
    say("2 對位：三個 marker 對到設計圖，第四個檢查誤差 → 照片和設計圖疊在一起")
    yield
    page.show_step(2)
    page.wand_at(*sc["flake_center"])
    page.zoom_sample()
    say("3 描 flake：魔術棒在目標上點一下，邊緣自動描出來")
    yield
    page.auto_others()
    say("3 描 flake：旁邊那片也自動找出來（繞線要避開）")
    yield
    page.show_step(3)
    page.add_array(n=4, w=1.0, s=3.0)
    page.zoom_sample()
    say("4 電極：放四條等寬等距的 contact")
    yield
    page._read_lead_params()
    work, _ctx = page.route_work()
    res = yield work                                     # 繞線算得久：在背景算，畫面不會停住
    if res:
        page.apply_routes(res)
    page.zoom_photo()
    n = len(res["routes"]) if res else 0
    say(f"範例做完了：自動繞了 {n} 條引線接到外圍、避開旁邊的 flake。可以自己拖拖看；第 5 步匯出 GDS / DXF。"
        "要做自己的：按「新設計」", "ok")


def _run(page, sc, step_ms, on_done, sample=""):
    from .flake_page import FLAKE_ROLES
    app = page.app
    if app.dead:
        return
    mine = {k: copy.deepcopy(page.st[k]) for k in KEEP if k in page.st}
    page.new_design(ask=False)                           # 上一次的範例還在的話，這裡會先把圖層表放回來
    layers = page.layers.to_list()                       # 使用者自己的圖層表
    page.demo_keep = {"layers": layers, "template": mine.get("template") or "", "demo": sc["template"]}
    ui = [(v, v.get()) for v in (page.mat_var, page.role_var, page.tol_var)]
    page.mat_var.set("graphene")
    page.role_var.set(FLAKE_ROLES["target"])
    page.tol_var.set(12)
    d = page.d
    if sample:
        d["sample"] = sample
    gen = _steps(page, sc, app.status)

    def finish():
        for k in KEEP:
            if k in mine:
                page.st[k] = mine[k]
            else:
                page.st.pop(k, None)
        for v, x in ui:
            v.set(x)
        app.state["flake_layers"] = layers
        app.save_state_soon()
        if page.d is d:                                  # 範例不算「還沒存檔的設計」
            page.dirty = False
            page._cancel_autosave()
            autosave.clear("flake")
            page._update_name()
        if on_done is not None:
            on_done()

    def step(value=None):
        if app.dead:
            return
        if page.d is not d:                              # 中途按了「新設計」或開別的檔：停
            finish()
            return
        try:
            job = gen.send(value)
        except StopIteration:
            finish()
            return
        except Exception:
            finish()
            raise
        if job is None:
            page.frame.after(step_ms, step)
            return
        app.status("4 電極：自動繞線計算中…")

        def work():
            try:
                res = job()
            except Exception as e:                       # noqa: BLE001 - 算不出來就停在電極這一步，不要卡住
                app.post(("call", lambda e=e: (app.status(f"範例的自動繞線沒算出來：{e}", "error"), finish())))
                return
            app.post(("call", lambda: step(res)))
        app.submit(work)
    step()
