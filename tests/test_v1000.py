"""v0.100.0：給第一次來的人看的 README、準確度的表、Flake 頁範例。"""
import importlib.util
import os
import re
from urllib.parse import unquote

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


@pytest.mark.parametrize("name", ["README.md", "README.en.md", "docs/manual.md", "docs/validation.md", "docs/validation.en.md"])
def test_links_exist(name):
    """文件裡的圖、檔案連結都要在（README 是別人看到的第一個東西）。"""
    text = _read(name)
    base = os.path.dirname(os.path.join(ROOT, name))
    links = [unquote(x) for x in re.findall(r"\]\((?!http|#)([^)#\s]+)", text)]
    assert [x for x in links if not os.path.exists(os.path.join(base, x))] == []


def test_readme_stays_short():
    """README 給第一次來的人看：一頁以內；細節放 docs/manual.md。"""
    for name in ("README.md", "README.en.md"):
        text = _read(name)
        assert len(text.splitlines()) < 110, name
        assert "docs/images/flake.png" in text
        assert "selftest" not in text and "publish.bat" not in text, "開發用的東西放 docs/"
    assert "Traditional Chinese only" in _read("README.en.md"), "英文讀者要先知道介面只有中文"


def test_version_100_is_newer_than_99():
    from magic.yeep_core.updater_base import parse_version
    assert parse_version("0.100.0") > parse_version("0.99.0") > parse_version("0.10.0")


def test_validation_table_matches_code():
    """docs/validation*.md 的數字是現在的程式算出來的（容許不同電腦最後一位不同）。"""
    spec = importlib.util.spec_from_file_location("magic_validation", os.path.join(ROOT, "tools", "validation.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    data = mod.build()
    assert len(data) >= 15

    def cells(text):
        rows = [r.split("|")[1:4] for r in text.split("\n## ")[0].splitlines() if r.startswith("| ") and "---" not in r][1:]
        return [(a.strip(), float(b.split()[0]), float(c.split()[0])) for a, b, c in rows]
    for lang, name in (("zh", "validation.md"), ("en", "validation.en.md")):
        have, want = cells(_read("docs", name)), cells(mod.table(data, lang))
        assert [h[0] for h in have] == [w[0] for w in want]
        for h, w in zip(have, want):
            assert h[1] == w[1] and abs(h[2] - w[2]) <= 0.004 * abs(w[2]), (h, w)
    for zh, _en, truth, got, _u, _f in data:
        assert abs(got / truth - 1) < 0.03, (zh, truth, got)
