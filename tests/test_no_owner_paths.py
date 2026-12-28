"""公開的程式、文件裡不能有擁有者自己的資料夾名稱、使用者名稱、電腦名稱（v0.123.0；CLAUDE.md「擁有者和使用者分開」）。
用樣子判斷、不把真的名字寫在這裡：不然這個檔自己就洩漏了。範例路徑請寫「你的名字」「01 Name」「09 Demo project」。"""
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULES = {
    "Users 底下的真人資料夾（範例請寫「你的名字」或「01 Name」）": re.compile(r"\d\d Users[\\/]+\d\d (?!Name\b)[A-Z]\w+"),
    "真的專案資料夾名稱（範例請寫「09 Demo project」）": re.compile(r"\b\d\d [A-Z][A-Za-z]*(?:S|Se|Te)2 project"),
    "電腦名稱": re.compile(r"\bDESKTOP-[A-Z0-9]{6,}\b"),
    "Windows 使用者資料夾": re.compile(r"[A-Z]:[\\/]+Users[\\/]+(?!User\b|\w*LONGNA|<|%|\.|你|使用者|x\b|me\b|a\b|b\b)[A-Za-z]\w+"),
    "Tailscale / 內網位址": re.compile(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b|\b[\w-]+\.ts\.net\b"),
}


def _files():
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout.split("\n")
        names = [n for n in out if n]
    except OSError:
        names = []
    paths = [ROOT / n for n in names] or [p for p in ROOT.rglob("*") if ".git" not in p.parts]
    return [p for p in paths if p.is_file() and p.suffix in (".py", ".md", ".json", ".yml", ".bat", ".txt", ".html", ".svg")]


def test_public_files_have_no_owner_paths():
    bad = []
    for p in _files():
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for what, pat in RULES.items():
                m = pat.search(line)
                if m:
                    bad.append(f"{p.relative_to(ROOT)}:{n} {what}：{m.group(0)}")
    assert not bad, "\n".join(bad[:30])


def test_the_rules_catch_what_they_should():
    for good, sample in ((False, r"…\00 Users\03 Alice\00 Samples"), (False, "11 WTe2 project/202"), (False, "DESKTOP-AB12CD3"),
                         (False, r"C:\Users\alice\Desktop"), (False, "100.101.102.103"), (True, r"…\00 Users\01 Name\00 Samples"),
                         (True, "09 Demo project"), (True, r"C:\Users\User\x")):
        assert (not any(p.search(sample) for p in RULES.values())) == good, sample
