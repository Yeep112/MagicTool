"""PPMS：自訂公式擬合（自己打函數、設參數範圍；結果和誤差存進 result.json）。"""
from ..core import customfit as CF
from ..core.registry import P, analysis


@analysis("PPMS", "自訂公式擬合", group="參數萃取", icon="f(x)", order=90,
          params=CF.make_params(P, "PPMS", "Temperature (K)", "Bridge 1 Resistance (Ohms)", "R0 + A*T^2", "T",
                                "R0 = 1; A = 0.001"),
          compute=CF.compute("PPMS"),
          help="自己打公式（例如 R0 + A*T^2、R0*exp(Ea/T)），設參數的初始值和範圍（A = 1e-3 [0, 1]），"
               "或選常用的範本（費米液體、冪次、熱激發、VRH、Kondo）。用最小平方擬合，給參數 ± 誤差、R²；"
               "下面畫殘差看公式哪裡不合。匯出時公式、參數設定和結果都存進 result.json（可以重現）。")
def ppms_custom_fit(fig, items, p, data=None):
    return CF.draw(fig, items, p, data, "PPMS")
