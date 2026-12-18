"""v0.73.0：Raman 依製程步驟比較（同一片）。"""
import numpy as np


def _spec(path, g, d2):
    x = np.arange(1100.0, 3000.0, 1.05)
    lor = lambda x0, w, a: a * (w / 2) ** 2 / ((x - x0) ** 2 + (w / 2) ** 2)  # noqa: E731
    y = 1800 + 0.05 * (x - 1100) + lor(g, 14, 300) + lor(d2, 30, 900)
    with open(path, "w", encoding="utf-8") as f:
        f.write("Raman shift (cm-1) Intensity\n" + "\n".join(f"{a:.3f} {b:.3f}" for a, b in zip(x, y)) + "\n")
    return str(path)


def test_step_words():
    from magic.raman import steps_compare as S
    assert S.step_of("901_before_transfer.txt") == ("轉移前", 1)
    assert S.step_of("901_transfer.txt")[0] == "轉移後" and S.step_of("901_退火.txt")[0] == "退火後"
    assert S.step_of("901_after_etch.txt")[0] == "蝕刻後" and S.step_of("901_x.txt")[1] is None


def test_steps_compare_orders_and_reports(tmp_path):
    from magic import runner
    files = [_spec(tmp_path / "901_etch.txt", 1590, 2690), _spec(tmp_path / "901_transfer.txt", 1582, 2678),
             _spec(tmp_path / "901_anneal.txt", 1586, 2682)]
    _fig, res = runner.run("Raman", "依製程步驟比較（同一片）", files)
    assert res.summary["steps"] == ["轉移後", "退火後", "蝕刻後"], res.summary
    card = {k: v for k, v, *_ in res.card}
    assert card["ΔG"].startswith("+8") and card["Δ2D"].startswith("+12"), res.card
    t = res.tables["步驟比較"]
    assert list(t["步驟"]) == ["轉移後", "退火後", "蝕刻後"] and abs(t["G 位置 (cm⁻¹)"].iloc[0] - 1582) < 0.5
