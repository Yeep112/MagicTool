"""v0.64：在 Flake 定位視窗裡開的小視窗（開檔、存檔、選資料夾、選顏色、訊息、問一句話、各種設定小視窗）掛在 Flake 視窗上。

Flake 在自己的視窗（app.flake_win）之後，Flake 的程式還是寫 parent=app.root / transient(app.root)：
Windows 會把主視窗一起拉到前面、小視窗跑到主視窗上面（不在 Flake 旁邊）。這裡一次改掉，不用改幾十個地方：
  ‧ tkinter 的 commondialog（messagebox、filedialog、colorchooser 都用它）：parent 沒給或給主視窗 → 換成 Flake 視窗
  ‧ simpledialog（askstring、askfloat…）：同上
  ‧ Toplevel.transient(主視窗)：同上
什麼時候換：鍵盤焦點在 Flake 視窗裡（或焦點不在這個軟體、而現在操作的是 Flake）。在主視窗操作時完全不變。
Mac（flake_win 是 None，Flake 在主視窗裡）不做任何事。
"""
from __future__ import annotations

import tkinter as tk

_APP = None
_INSTALLED = False


def owner(app=None, focus="auto"):
    """要把小視窗掛到哪：Flake 視窗 → 那個 Toplevel；其他情況 → None（照原本的）。
    focus：測試用，可以直接給焦點所在的元件（None = 焦點不在這個軟體）。"""
    app = app or _APP
    fw = getattr(app, "flake_win", None) if app is not None else None
    if fw is None:
        return None
    try:
        if not fw.winfo_exists() or str(fw.state()) == "withdrawn":
            return None
    except tk.TclError:
        return None
    if focus == "auto":
        try:
            focus = app.root.focus_get()
        except (tk.TclError, KeyError):
            focus = None
    if focus is not None:
        try:
            top = focus.winfo_toplevel()
        except (tk.TclError, AttributeError):
            return None
        return fw if top is fw else None
    fl = getattr(app, "pages", {}).get("Flake")
    return fw if fl is not None and getattr(app, "current", None) is fl else None


def _swap(parent):
    """parent 是主視窗（或沒給）而且現在在 Flake 視窗 → Flake 視窗；不然照原本的。"""
    app = _APP
    if app is None:
        return parent
    if parent is not None and parent is not app.root:
        return parent
    o = owner(app)
    return o if o is not None else parent


def install(app):
    """App 建好之後呼叫一次（重複呼叫只換 app，不會包兩層）。"""
    global _APP, _INSTALLED
    _APP = app
    if _INSTALLED:
        return
    _INSTALLED = True
    from tkinter import commondialog, simpledialog

    orig_show = commondialog.Dialog.show

    def show(self, **options):
        try:
            p = self.options.get("parent")
            np_ = _swap(p)
            if np_ is not p:
                self.options["parent"] = np_
                if self.master is None or self.master is getattr(_APP, "root", None):
                    self.master = np_
        except Exception:                       # noqa: BLE001 - 換不了就照原本的開
            pass
        return orig_show(self, **options)
    commondialog.Dialog.show = show

    orig_init = simpledialog.Dialog.__init__

    def init(self, parent, title=None):
        return orig_init(self, _swap(parent), title)
    simpledialog.Dialog.__init__ = init

    orig_tr = tk.Wm.wm_transient

    def wm_transient(self, master=None):
        if master is not None:
            master = _swap(master)
            if master is self:                  # Flake 視窗自己不能掛在自己上面
                return None
        return orig_tr(self, master)
    tk.Wm.wm_transient = wm_transient
    tk.Wm.transient = wm_transient
