"""頁面分段建（v0.99）：Flake、AFM 這種元件很多的頁面，一次建完畫面會停 1–4 秒。

用法：頁面的 _build 寫成產生器（每建好一段就 yield），__init__ 最後叫 self.start_build(self._build(), steps)。
  steps=False（平常：使用者點過去、測試）  → 馬上全部建完，和以前一樣。
  steps=True （App._prebuild 在空檔預建） → 只做第一段；之後每次 build_more() 做一段，中間滑鼠、鍵盤有反應。
還沒建完的頁面不會放進 app.pages，別的程式看不到半成品；建到一半使用者就點過去 → App.page() 叫 finish_build() 當場做完。
"""
from __future__ import annotations


class StepBuild:
    STEP_BUILD = True
    _building = None

    def start_build(self, gen, steps=False):
        self._building = gen
        if steps:
            self.build_more()
        else:
            self.finish_build()

    def build_more(self):
        """再建一段。→ 還有沒有下一段（False = 全部建好了）。出錯照樣往外丟（和以前 __init__ 出錯一樣）。"""
        if self._building is None:
            return False
        try:
            next(self._building)
            return True
        except StopIteration:
            self._building = None
            return False
        except BaseException:
            self._building = None
            raise

    def finish_build(self):
        while self.build_more():
            pass
