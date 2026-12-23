"""開發用：在雲端工作區（Linux、xvfb）把開視窗的自我測試照順序整條跑完，只看「功能」。

用法：xvfb-run -a -s "-screen 0 1920x1080x24 -dpi 96" python tools/gui_func_check.py
  - 關掉排版檢查：這裡的字型比較寬會誤報，而且一誤報後面的檢查就全部被擋掉（v0.99.0 因此漏掉一項，雲端 7 台沒過）。
  - 某一項沒過：印一行「@@ 項目 | 沒過的那一行 | 原因」，繼續跑下一項。
  - 有沒過的：再用改之前的版本跑一次比對，兩版都沒過 = 這裡的環境，不是改壞的。
不能代替雲端測試：排版、流暢度、Windows / Mac 還是要看 GitHub Actions。收更新、發佈都不會用到這支。
裝有 Tk 8.6 的 Python 的方法記在 docs/worklog.md 的 v0.97.0。
"""
import functools
import os
import re
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["GITHUB_ACTIONS"] = "true"          # 當成雲端跑：不讀、不寫「上次沒過的」紀錄，不等電腦變快

from magic import selftest as ST  # noqa: E402
from magic.yeep_core import layoutcheck as LC  # noqa: E402

FAILED = []


def keep_going(name, fn):
    @functools.wraps(fn)
    def run(*a, **k):
        try:
            return fn(*a, **k)
        except Exception as e:                  # noqa: BLE001 - 記下來，繼續跑下一項
            tb = [x for x in traceback.extract_tb(e.__traceback__) if x.filename.endswith("selftest.py")]
            why = f"{type(e).__name__}: {str(e)[:160]}".replace("\n", " ")
            FAILED.append(name)
            print(f"@@ {name} | {(tb[-1].line if tb else '')[:150]} | {why}", flush=True)
            return None
    return run


def main():
    LC.audit = lambda *a, **k: ([], [])
    ST._layout_audit = lambda *a, **k: []
    with open(ST.__file__, encoding="utf-8") as f:
        src = f.read()
    for name in re.findall(r"^def (_gui_\w+)\(app, root, pump\)", src, re.M):
        setattr(ST, name, keep_going(name, getattr(ST, name)))
    ST.main(gui=True, require_gui=True)
    print(f"\n功能檢查：{len(FAILED)} 項沒過" + ("：" + "、".join(FAILED) if FAILED else ""))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
