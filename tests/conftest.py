"""pytest 共用設定：暫存資料放在 magic_pytest_ 開頭的資料夾（跑完就刪；不再留下 pytest-of-<使用者>）。

自己加 --basetemp 時照你給的。跑完（不管有沒有過）atexit 會刪掉（magic/yeep_core/tmpfiles.py 有記下來）；
當掉留下的，下次開 Magic Tool 時 sweep_old("magic_") 會清掉。
"""
import os

os.environ.setdefault("YEEP_NO_GH_TOKEN", "1")      # 測試不借用這台電腦的 GitHub 登入（v0.64.0）
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from magic.yeep_core import tmpfiles as _TMP  # noqa: E402
from magic.yeep_core import receivemark as _RM  # noqa: E402
from magic.yeep_core import testguard as _TG  # noqa: E402

# v0.82.0（yeep-core 1.13.0 testguard）：收更新紀錄（.git/yeep-receive.json）只能讀寫暫存資料夾裡的。
# 使用者電腦上有真的開發資料夾（D:\\MagicTool、D:\\LowTempAnalysis…），測試讀到真的紀錄，結果就跟著那台電腦最近收了什麼變；
# 雲端沒有那些資料夾、測試會過，所以碰到就直接失敗，雲端也抓得到。
_TG.guard_receivemark(_RM, hint="收更新的測試請把 root／here 指到 tmp_path")
# 所有軟體共用的資料（identity.json、sample_tags.json、telegram.json）也一樣（yeep-core 1.14.0）：
# 要用到的測試先 monkeypatch.setenv("YEEP_DATA", str(tmp_path))，沒指到暫存就直接失敗。
from magic.yeep_core import identity as _ID, sampletags as _ST, telegram as _TGM  # noqa: E402
_TG.guard_shared_data(_ID, _ST, _TGM, hint='先 monkeypatch.setenv("YEEP_DATA", str(tmp_path))')


def pytest_configure(config):
    if not getattr(config.option, "basetemp", None) and not hasattr(config, "workerinput"):
        config.option.basetemp = _TMP.mkdtemp(prefix="magic_pytest_")
    if not hasattr(config, "workerinput"):               # 自己給的 --basetemp 可能不在系統暫存裡：也算暫存
        roots = [r for r in os.environ.get(_TG.ENV_ROOTS, "").split(os.pathsep) if r]
        os.environ[_TG.ENV_ROOTS] = os.pathsep.join(roots + [str(config.option.basetemp)])
    if not os.environ.get("YEEP_NETWORK"):                 # 共用的離線模式開關：測試不碰你電腦上的
        os.environ["YEEP_NETWORK"] = os.path.join(str(config.option.basetemp), "network.json")
