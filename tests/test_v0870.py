"""v0.87.0：R–T 的摘要卡片多一格 RRR；範例資料預設選的檔真的會產生。"""
import numpy as np

from magic.core import qd


class _It:
    label = "f"


def _row(tc, rrr, ok=True, name="第1段 降溫 300→2 K"):
    return dict(item=_It(), name=name, tc=tc, res=dict(ok=ok, rrr=rrr))


def test_tc_card_rrr():
    rows = [_row(7.2, 1.9), _row(7.25, 1.9, name="第2段 升溫 2→300 K")]
    assert len(qd.tc_card(rows, "50%（中點）")) == 2, "預設不多一格（SQUID 沒有 RRR）"
    card = qd.tc_card(rows, "50%（中點）", rrr=True)
    assert len(card) == 3 and card[-1][0] == "RRR" and card[-1][1] == "1.9"
    assert len(qd.tc_card([_row(7.2, float("nan"))], "50%", rrr=True)) == 1, "沒量到室溫就不顯示"
    many = [_row(7.0 + k, 2.0, name=f"第{k + 1}段 降溫") for k in range(5)]
    assert len(qd.tc_card(many, "50%", rrr=True)) == 4, "最多 4 格"
    assert np.isfinite(7.2)


def test_demo_first_files_exist(tmp_path):
    import ast
    import os
    from magic.testdata import write_all
    src = open(os.path.join(os.path.dirname(qd.__file__), "..", "gui", "app.py"), encoding="utf-8").read()
    i = src.index("DEMO_FIRST = ")
    first = ast.literal_eval(src[i + len("DEMO_FIRST = "):src.index("}", i) + 1])
    write_all(str(tmp_path))
    for key, name in first.items():
        assert (tmp_path / key / name).is_file(), (key, name)
