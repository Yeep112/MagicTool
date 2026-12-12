"""試抽共用核心：把 magic/yeep_core 複製成獨立的套件 yeep_core，並確認每個模組不靠 Magic Tool 也能 import。

    python tools/extract_yeep_core.py [輸出資料夾]        預設 dist/yeep_core_pkg

做什麼
  1. 複製 magic/yeep_core/*.py → <輸出>/yeep_core/（不改內容：裡面本來就只用相對 import 自己）
  2. 寫 pyproject.toml（套件名稱 yeep-core、版本 = Magic Tool 的版本、Python ≥ 3.9）和 README
  3. 開一個乾淨的 Python（-I：不看目前資料夾、不看使用者的套件設定），只把 <輸出> 加進 sys.path，
     一個一個 import yeep_core.<模組>；任何一個失敗就列出來

2026-12-12 起 yeep_core 的正本已經搬到獨立 repo Yeep112/yeep-core（1.0.0），magic/yeep_core 是用 yeep-core 的
tools/vendor.py 複製來的固定版本（見 docs/core-modules.md）。這個工具留著：pytest（tests/test_journal.py）每次用它確認
複製進來的 yeep_core 不靠 Magic Tool 也能 import。要給別的軟體用，請用 yeep-core 的 tools/vendor.py，不要用這個。
"""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "magic" / "yeep_core"


def version():
    """版本號只寫在 release.json。"""
    import json
    try:
        return str(json.loads((ROOT / "release.json").read_text(encoding="utf-8"))["version"])
    except (OSError, ValueError, KeyError):
        return "0.0.0"


def modules():
    return sorted(p.stem for p in SRC.glob("*.py") if p.stem != "__init__")


def extract(out):
    out = pathlib.Path(out)
    pkg = out / "yeep_core"
    if pkg.exists():
        shutil.rmtree(pkg)
    pkg.mkdir(parents=True)
    for p in SRC.glob("*.py"):
        shutil.copy2(p, pkg / p.name)
    (out / "pyproject.toml").write_text(
        "[build-system]\nrequires = [\"setuptools>=61\"]\nbuild-backend = \"setuptools.build_meta\"\n\n"
        "[project]\nname = \"yeep-core\"\n"
        f"version = \"{version()}\"\n"
        "description = \"Yeep 的軟體共用核心（設定、身分、Google Sheet、研究日誌、編號規則…）\"\n"
        "requires-python = \">=3.9\"\n\n[tool.setuptools]\npackages = [\"yeep_core\"]\n", encoding="utf-8")
    (out / "README.md").write_text(
        "# yeep_core（試抽）\n\n從 Magic Tool 的 `magic/yeep_core/` 自動產生，不要直接改這裡。\n"
        f"來源版本：Magic Tool v{version()}。模組：{'、'.join(modules())}。\n", encoding="utf-8")
    return pkg


def check(out):
    """乾淨的 Python 只看 <out>：每個模組 import 一次。回傳 [(模組, 錯誤)]（全部成功 = []）。"""
    code = ("import importlib, sys, json\n"
            f"sys.path.insert(0, {str(pathlib.Path(out))!r})\n"
            "bad = []\n"
            f"for m in {modules()!r}:\n"
            "    try:\n"
            "        importlib.import_module('yeep_core.' + m)\n"
            "    except Exception as e:\n"
            "        bad.append([m, type(e).__name__ + ': ' + str(e)])\n"
            "assert 'magic' not in sys.modules, 'yeep_core 裡有東西 import 了 magic'\n"
            "print(json.dumps(bad, ensure_ascii=False))\n")
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, encoding="utf-8",
                       env=env, cwd=str(pathlib.Path(out)), timeout=120)
    if r.returncode != 0:
        return [("（整個）", (r.stderr or r.stdout).strip()[-800:])]
    import json
    return [tuple(x) for x in json.loads(r.stdout.strip().splitlines()[-1])]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    out = pathlib.Path(argv[0]) if argv else ROOT / "dist" / "yeep_core_pkg"
    extract(out)
    bad = check(out)
    print(f"yeep_core v{version()} → {out}（{len(modules())} 個模組）")
    for m, e in bad:
        print(f"  ✗ {m}：{e}")
    print("✓ 每個模組都能單獨 import" if not bad else f"✗ {len(bad)} 個模組不能單獨 import")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
