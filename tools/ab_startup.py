"""python startup.py <repo> <資料夾（狀態）> [關掉前等幾秒]：照真的啟動程式開一次，印出 startup.log 最後一段。"""
import os, sys, time
repo, data = sys.argv[1:3]; wait = float(sys.argv[3]) if len(sys.argv) > 3 else 12
os.chdir(repo); sys.path.insert(0, repo)
os.environ["MAGIC_DATA"] = data; os.environ["YEEP_DATA"] = data; os.makedirs(data, exist_ok=True)
import tkinter
loop0 = tkinter.Misc.mainloop
def loop(self, n=0):
    from magic.gui import startup_trace as ST
    def bye():
        tr = ST.current()
        if tr is not None: tr.flush()
        self.quit()
    self.after(int(wait * 1000), bye); loop0(self, n)
tkinter.Misc.mainloop = loop; tkinter.Tk.mainloop = loop
from magic.gui import launcher as L
L.main(None, check_updates=False)
