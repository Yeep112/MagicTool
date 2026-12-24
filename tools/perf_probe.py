"""A/B：同一台機器比舊版和新版的切頁時間（只在 claude/perf-ab 分支）。"""
import os, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = r'''
import sys,os,time,statistics as st
R,V=sys.argv[1],sys.argv[2]
sys.path.insert(0,R); os.chdir(R)
from magic.yeep_core import tmpfiles as TMP
D=os.environ["MAGIC_DATA"]=TMP.mkdtemp("magic_sw_")
import tkinter as tk, matplotlib; matplotlib.use("TkAgg")
from magic.gui.app import App, prepare
from magic.gui import theme as T
if V.startswith("theme"): T.DEFAULT_THEME=V[-1]
if V=="frame":
    from magic.gui import skin
    class F(tk.Frame):
        def __init__(self,parent,bg=None,r=12,line=None,fill=None):
            super().__init__(parent,bg=fill or T.CARD,highlightthickness=1,highlightbackground=line or T.BORDER)
    skin.CardCanvas=F
if V=="noprop":
    from magic.gui import widgets as W, app as A
    o=W.card
    def card(p,pad=12):
        a,b=o(p,pad); a.pack_propagate(False); return a,b
    A.card=card
if V=="nottk":
    from magic.gui import skin
    skin._apply_button=lambda *a,**k:None
root=tk.Tk(); root.withdraw(); t0=time.perf_counter(); prepare(root)
if V=="noicon":
    from magic.gui import skin; from tkinter import ttk; ttk.Button=skin._Button
app=App(root,check_updates=False); root.deiconify(); root.geometry("1440x900+0+0"); root.update(); t1=time.perf_counter()
def pump(t):
    e=time.time()+t
    while time.time()<e: root.update(); time.sleep(.005)
if V=="nofilm" and getattr(app,"film",None): app.film.pack_forget(); app.segment.on_layout=None
pump(6)
if hasattr(app,"hide_home"): app.hide_home()
app.open_demo(); pump(6)
r={}; K=["PPMS","SQUID","Raman","Etching","AFM","Samples"]
for k in K: app.segment.select(k); pump(1)
for n in range(15):
    for k in K:
        t=time.perf_counter(); app.segment.select(k); root.update_idletasks(); root.update(); r.setdefault(k,[]).append((time.perf_counter()-t)*1000); pump(.12)
m={k:round(st.median(v),1) for k,v in r.items()}
print("AB",V.ljust(8),os.path.basename(R).ljust(10),"open",round((t1-t0)*1000),"avg",round(sum(m.values())/6,1),m,flush=True)
app.close(); TMP.remove(D)
'''
old = os.path.join(os.path.dirname(ROOT), "old")
subprocess.check_call(["git", "fetch", "-q", "--depth=1", "origin", "0146905cf5df32ac2a6a7ce13286b638b067ce14"], cwd=ROOT) if subprocess.call(["git", "cat-file", "-e", "0146905cf5df32ac2a6a7ce13286b638b067ce14"], cwd=ROOT) else None
subprocess.check_call(["git", "worktree", "add", "-q", old, os.environ.get("OLD", "0146905cf5df32ac2a6a7ce13286b638b067ce14")], cwd=ROOT)
p = os.path.join(ROOT, "ab_run.py")
open(p, "w", encoding="utf-8").write(CODE)
for k in range(3):
    for r, v in ((old, "old"), (ROOT, "new"), (ROOT, "noprop"), (ROOT, "frame"), (ROOT, "nottk")):
        subprocess.call([sys.executable, p, r, v])
