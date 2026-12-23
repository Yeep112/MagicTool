"""v0.101.0：Bruker NanoScope（.spm、.000…）、Renishaw .wdf、一顆樣品從頭到尾的範例。
和真的檔案、別的軟體的比對用 tools/compare_formats.py（要自己準備檔案，不進 repo）。"""
import os
import subprocess
import sys

import numpy as np
import pytest

from magic.afm import io as AIO
from magic.afm import nanoscope as NS
from magic.afm import recipe
from magic.readers import detect, load
from magic.testdata import nanoscope_spm, renishaw_wdf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _z(ny=40, nx=60):
    z = np.zeros((ny, nx))
    z[5:20, 10:30] = 30.0                               # 不對稱：上下、左右翻了看得出來
    return z


@pytest.mark.parametrize("version,said", [(0x05120000, 2), (0x08150300, 2), (0x09300201, 2), (0x09300201, 4), (0x09700105, 4)])
def test_nanoscope_height_and_orientation(tmp_path, version, said):
    """9.2 版以後實際存 4 個位元組、換算照檔頭寫的位元組數（弄錯差 65536 倍）。"""
    p = nanoscope_spm(str(tmp_path / "a.spm"), _z(), xum=6.0, version=version, said=said)
    img = AIO.read(p)
    assert img.channel == "Height Sensor" and img.unit == "nm" and img.is_height
    assert np.abs(img.data - _z()).max() < 0.13
    assert img.xreal == pytest.approx(6.0) and img.yreal == pytest.approx(4.0)
    assert img.meta["channels"] == ["Phase", "Height Sensor"] and img.meta["direction"] == "Forward"
    assert AIO.read(p, "Phase").channel == "Phase"


def test_nanoscope_partial_and_odd_sizes(tmp_path):
    p = nanoscope_spm(str(tmp_path / "a.spm"), _z(), xum=6.0, phase=False)
    b = open(p, "rb").read()
    n = 40 * 60 * 4

    def variant(name, *reps):
        x = b
        for old, new in reps:
            assert old in x
            x = x.replace(old, new.ljust(len(old)) if len(new) <= len(old) else new)
        q = str(tmp_path / name)
        with open(q, "wb") as f:
            f.write(x)
        return q
    half = NS.read(variant("half.spm", (f"Data length: {n}".encode(), f"Data length: {n // 2}".encode())))
    assert half.data.shape == (20, 60) and half.yreal == pytest.approx(2.0)             # 掃到一半
    sq = NS.read(variant("sq.spm", (b"Aspect Ratio: 1:1", b"Aspect Ratio: 0.5"), (b"6000 4000 nm", b"6000 6000 nm")))
    assert sq.yreal == pytest.approx(4.0)                                               # 長寬比寫成小數：像素是正方形
    ec = variant("ec.spm", (b"\\*File list\r\n\\Version", b"\\*EC File list\r\n\\Version"))
    assert NS.sniff(ec)
    short = str(tmp_path / "short.spm")
    with open(short, "wb") as f:
        f.write(b[:-1000])
    with pytest.raises(ValueError, match="不完整"):
        NS.read(short)


def test_numeric_extension_is_checked_by_content(tmp_path):
    good = nanoscope_spm(str(tmp_path / "flake.003"), _z())
    (tmp_path / "backup.001").write_bytes(b"zip part")
    (tmp_path / "force.004").write_bytes(b"\\*Force file list\r\n\\Version: 0x05120000\r\n")
    assert AIO.list_files(str(tmp_path)) == [good]
    assert AIO.is_multi(good) and recipe.height_files(str(tmp_path)) == [good]
    with pytest.raises(ValueError):
        NS.read(str(tmp_path / "force.004"))


W = np.linspace(1200.0, 2900.0, 300)


def _spec(a):
    return 50 + a * np.exp(-((W - 2680) / 15) ** 2)


def test_wdf_single_and_series(tmp_path):
    p = renishaw_wdf(str(tmp_path / "a.wdf"), W[::-1], _spec(900)[::-1])
    assert detect(p) == "Raman"
    ds = load(p)
    x, y = ds.df.iloc[:, 0].to_numpy(), ds.df.iloc[:, 1].to_numpy()
    assert np.all(np.diff(x) > 0) and np.allclose(x, W, atol=1e-3) and np.allclose(y, _spec(900), atol=1e-2)
    assert "雷射 532.0 nm" in ds.header["raw"] and "map" not in ds.header
    s = load(renishaw_wdf(str(tmp_path / "s.wdf"), W, [_spec(100), _spec(300)]))
    assert "map" not in s.header and "平均光譜" in s.notes[0]
    assert np.allclose(s.df.iloc[:, 1], _spec(200), atol=1e-2)


@pytest.mark.parametrize("dx,dy", [(0.5, 1.0), (-0.5, 1.0), (0.5, -1.0)])
def test_wdf_map_positions(tmp_path, dx, dy):
    """每一點放在自己的位置（來回掃、往負的方向掃都一樣）；沒量完的留空白。"""
    nx, ny, x0, y0 = 5, 4, 100.0, -20.0
    xy, sp = [], []
    for j in range(ny):
        for i in (range(nx) if j % 2 == 0 else reversed(range(nx))):         # 蛇形
            xy.append((x0 + dx * i, y0 + dy * j))
            sp.append(_spec(10 * i + j + 1))
    k = nx * ny - 3
    ds = load(renishaw_wdf(str(tmp_path / f"m{dx}{dy}.wdf"), W, sp[:k], xy=xy[:k], grid=(x0, y0, dx, dy, nx, ny), capacity=nx * ny))
    m = ds.header["map"]
    assert m["cube"].shape == (ny, nx, W.size) and np.all(np.diff(m["x"]) > 0) and np.all(np.diff(m["y"]) > 0)
    for (px, py), s in zip(xy[:k], sp[:k]):
        i, j = int(np.argmin(abs(m["x"] - px))), int(np.argmin(abs(m["y"] - py)))
        assert np.allclose(m["cube"][j, i], s, atol=1e-2)
    assert int(np.isnan(m["cube"][:, :, 0]).sum()) == 3
    assert any("沒有做完" in n for n in ds.notes)


def test_wdf_wavelength_axis_and_errors(tmp_path):
    lam = 1e7 / (1e7 / 532.0 - W)
    ds = load(renishaw_wdf(str(tmp_path / "nm.wdf"), lam, _spec(500), unit=3))
    assert np.allclose(ds.df.iloc[:, 0], W, atol=0.2)
    p = renishaw_wdf(str(tmp_path / "ev.wdf"), W, _spec(1), unit=4)
    with pytest.raises(ValueError, match="Raman shift"):
        load(p)
    q = str(tmp_path / "cut.wdf")
    with open(q, "wb") as f:
        f.write(open(p, "rb").read()[:900])
    with pytest.raises(ValueError):
        load(q)


def test_story_is_isolated(tmp_path):
    """範例的程式：設定、共用資料、訊息、連線狀態全部指到暫存；用的是同一顆樣品的檔案。"""
    code = ("import os,sys;from magic.gui import story as s;s.isolate(sys.argv[1]);"
            "from magic.core import settings as S;from magic.yeep_core import identity,netstate,sampletags,yeepmsg,hubstatus,sharedqueue,telegram;"
            "netstate.set_offline_mode(True);"
            "from magic.core import hubcard,yeeplink;"
            "print('\\n'.join(map(str,[S.data_dir(),netstate.mode_path(),os.environ['YEEP_DATA'],os.environ['YEEP_QUEUES'],"
            "os.environ['YEEP_TELEGRAM'],yeeplink.msg_base(),hubcard.status_dir()])));"
            "p=s.write_data(sys.argv[1]+'/samples');"
            "print(*[p[k] for k in ('afm','raman','ppms')],p['scene']['photo'],sep='\\n')")
    r = subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
    assert r.returncode == 0, r.stderr[-800:]
    lines = r.stdout.split("\n")[:-1]
    assert len(lines) == 11 and all(os.path.normcase(x).startswith(os.path.normcase(str(tmp_path))) for x in lines), lines
    assert all(os.sep + "901" + os.sep in x and os.path.isfile(x) for x in lines[7:]), lines[7:]
