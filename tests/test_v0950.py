"""v0.95.0：收更新的輕量模式（只有雲端全部通過之後、而且沒有要求整套時才開）；
沒有可讀檔案的資料夾不記住；電腦一直都慢時不白等。合成資料。"""
import ast
import os

from magic import updater
from magic.core import perfhist
from magic.core.panes import keep_folder

ROOT = os.path.dirname(os.path.dirname(__file__))


def test_receive_light_default_and_full_switch():
    assert updater.receive_light({}) is True
    assert updater.receive_light({"MAGIC_RECEIVE_FULL": "1"}) is False
    assert updater.receive_light({"MAGIC_RECEIVE_FULL": "0"}) is True


def test_light_only_after_cloud_success_and_never_from_plain_publish():
    src = open(os.path.join(ROOT, "magic", "updater.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    fn = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    rec = ast.unparse(fn["_receive"])
    i_gate, i_light = rec.index("if cstate != 'success'"), rec.index("receive_light()")
    assert i_gate < i_light, "輕量要在「雲端不是全部通過就不發佈」之後才決定"
    assert "cstate == 'success' and receive_light()" in rec
    pub = ast.unparse(fn["publish"])
    assert "os.environ.get(LIGHT_ENV) == '1' and bool(cloud)" in pub, "publish 自己不會決定輕量；不查雲端（cloud=False）時一律整套"
    assert "not light" in pub and "mark_tested" in pub, "「這台電腦完整測過」只記整套跑過的"
    assert pub.index("run_selftest(root, log, light=light)") < pub.index("cloud_check("), "發佈前還是會再確認一次雲端"


def test_selftest_light_is_ignored_on_cloud_and_without_release():
    src = open(os.path.join(ROOT, "magic", "selftest.py"), encoding="utf-8").read()
    assert "not os.environ.get(\"GITHUB_ACTIONS\") or os.environ.get(\"MAGIC_LIGHT_ON_CI\") == \"1\"" in src
    yml = open(os.path.join(ROOT, ".github", "workflows", "test.yml"), encoding="utf-8").read()
    assert "selftest --release --light" in yml and "MAGIC_LIGHT_ON_CI" in yml, "輕量這條路雲端也要實際走一次"
    assert yml.count("selftest --release\n") >= 2, "雲端原本整套的自我測試不能拿掉"
    assert "_gui_layout(app, root, pump)" in src.split("if _LIGHT[\"on\"]:", 1)[1][:900], "輕量也要跑排版檢查"
    main = open(os.path.join(ROOT, "magic", "__main__.py"), encoding="utf-8").read()
    assert "light=\"--light\" in rest" in main
    bat = open(os.path.join(ROOT, "收更新.bat"), encoding="ascii").read()          # bat 要保持 ASCII
    assert "receive %~1" in bat
    assert "receive %~2" in open(os.path.join(ROOT, "run_magic.bat"), encoding="ascii").read()


def test_keep_folder(tmp_path):
    good = str(tmp_path / "good")
    os.makedirs(good)
    empty = str(tmp_path / "logs")
    assert keep_folder(empty, True, good, good) == empty               # 有檔案：記現在這個
    assert keep_folder(empty, False, good, empty) == good              # 沒檔案：回到上一個有檔案的
    assert keep_folder(empty, False, None, empty) == empty             # 沒有上一個：不動
    assert keep_folder(empty, False, str(tmp_path / "gone"), empty) == empty   # 上一個已經不在了：不動
    assert keep_folder(good, False, good, good) == good


def test_always_slow(tmp_path, monkeypatch):
    rows = [{"time": f"2026-12-2{i} 10:00", "version": "0.9", "machine": perfhist.machine(), "bench": b}
            for i, b in enumerate((110, 209, 195, 199))]
    monkeypatch.setattr(perfhist, "read_all", lambda base=None: rows)
    assert perfhist.always_slow(None, 110, 1.5) is True                # 最近 3 次都 > 165
    assert perfhist.always_slow(None, 110, 2.0) is False
    rows[-1]["bench"] = 120
    assert perfhist.always_slow(None, 110, 1.5) is False               # 有一次恢復了 → 照舊等
    monkeypatch.setattr(perfhist, "read_all", lambda base=None: rows[:2])
    assert perfhist.always_slow(None, 110, 1.5) is False               # 紀錄不到 3 次
    assert perfhist.always_slow(None, None, 1.5) is False


def test_workflow_has_no_duplicate_keys():
    """v0.95.0 第一次推的時候少了一行 `- name:`，兩步的 if / run 疊在一起；一般的 YAML 讀取不會抱怨，GitHub 直接整個不跑。"""
    yaml = __import__("pytest").importorskip("yaml")

    class Strict(yaml.SafeLoader):
        pass

    def mapping(loader, node, deep=False):
        keys = [loader.construct_object(k, deep=deep) for k, _ in node.value]
        dup = sorted({str(k) for k in keys if keys.count(k) > 1})
        assert not dup, f"test.yml 第 {node.start_mark.line + 1} 行附近有重複的 key：{dup}"
        return yaml.SafeLoader.construct_mapping(loader, node, deep)
    Strict.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    for name in os.listdir(os.path.join(ROOT, ".github", "workflows")):
        if name.endswith((".yml", ".yaml")):
            with open(os.path.join(ROOT, ".github", "workflows", name), encoding="utf-8") as f:
                assert yaml.load(f.read(), Loader=Strict), name
