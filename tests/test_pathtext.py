"""v0.63：樣品頁左欄的根目錄太長時縮短成一行（保留最後幾層）。"""
from magic.core.pathtext import fit_path

P = r"D:\SynologyDrive\Lab\00 Users\01 Yeep\00 Samples"


def test_fits_keeps_full():
    assert fit_path(P, lambda t: len(t) <= 80) == P


def test_drops_leading_folders():
    assert fit_path(P, lambda t: len(t) <= 25) == r"…\01 Yeep\00 Samples"
    assert fit_path(P, lambda t: len(t) <= 14) == r"…\00 Samples"


def test_last_folder_kept_even_if_too_long():
    assert fit_path(P, lambda t: False) == r"…\00 Samples"
    assert fit_path(P, lambda t: False, min_keep=2) == r"…\01 Yeep\00 Samples"


def test_posix_and_edge_cases():
    assert fit_path("/home/u/data/samples", lambda t: len(t) <= 12) == "…/samples"
    assert fit_path("", lambda t: False) == ""
    assert fit_path("samples", lambda t: False) == "samples"
