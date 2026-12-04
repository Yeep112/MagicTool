"""SQUID：自訂公式擬合（自己打函數、設參數範圍；結果和誤差存進 result.json）。"""
from ..core import customfit as CF
from ..core.registry import P, analysis


@analysis("SQUID", "自訂公式擬合", group="參數萃取", icon="f(x)", order=90,
          params=CF.make_params(P, "SQUID", "Temperature (K)", "Moment (emu)", "C/(T - th) + chi0", "T",
                                "C = 0.01; th = 0; chi0 = 0"),
          compute=CF.compute("SQUID"),
          help="自己打公式（例如 C/(T - th) + chi0、M0*(1 - B*T^1.5)），設參數的初始值和範圍（B = 1e-4 [0, ]），"
               "或選常用的範本（Curie–Weiss、Bloch、Langevin）。用最小平方擬合，給參數 ± 誤差、R²；"
               "下面畫殘差看公式哪裡不合。匯出時公式、參數設定和結果都存進 result.json（可以重現）。")
def squid_custom_fit(fig, items, p, data=None):
    return CF.draw(fig, items, p, data, "SQUID")
