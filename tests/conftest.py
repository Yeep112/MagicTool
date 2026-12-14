"""pytest 共用設定：暫存資料放在 magic_pytest_ 開頭的資料夾（跑完就刪；不再留下 pytest-of-<使用者>）。

自己加 --basetemp 時照你給的。跑完（不管有沒有過）atexit 會刪掉（magic/yeep_core/tmpfiles.py 有記下來）；
當掉留下的，下次開 Magic Tool 時 sweep_old("magic_") 會清掉。
"""
import os

os.environ.setdefault("YEEP_NO_GH_TOKEN", "1")      # 測試不借用這台電腦的 GitHub 登入（v0.64.0）
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from magic.yeep_core import tmpfiles as _TMP  # noqa: E402


def pytest_configure(config):
    if not getattr(config.option, "basetemp", None) and not hasattr(config, "workerinput"):
        config.option.basetemp = _TMP.mkdtemp(prefix="magic_pytest_")
    if not os.environ.get("YEEP_NETWORK"):                 # 共用的離線模式開關：測試不碰你電腦上的
        os.environ["YEEP_NETWORK"] = os.path.join(str(config.option.basetemp), "network.json")
