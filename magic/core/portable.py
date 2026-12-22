"""v0.79 設定搬家：把設定、介面狀態（範本、釘選、常用…）和自己加的對照表打包成一個 zip，換電腦或量測電腦再匯入。不碰 Tk。

‧ 不帶走：金鑰、通行碼（token）、Apps Script 網址、試算表網址、service account 路徑（這些每台電腦自己設，也不該到處傳）；
  視窗位置（每台螢幕不一樣）；量測資料、蝕刻紀錄、樣品紀錄。
‧ 匯入：只收白名單裡的檔名；設定是「合併」：這台電腦原本的金鑰、網址留著；被蓋掉的檔先留一份 .bak。
"""
from __future__ import annotations

import copy
import json
import os
import time
import zipfile

from . import settings as S

SETTINGS = "settings.json"
STATE = "gui_state.json"
EXTRA = ("raman_materials.json", "raman_thickness.json", "om_thickness.json", "synonyms.json")   # data_dir() 裡自己加的對照表
MANIFEST = "magic_settings.json"
SECRET_WORDS = ("token", "secret", "password", "script_url", "service_account", "gsheet_key")
SECRET_KEYS = {("samples", "sheet")}                 # 試算表網址
LOCAL_STATE = ("flake_geo", "main_geo")              # 每台電腦自己的（視窗位置）
MAX_BYTES = 5 * 1024 * 1024


def is_secret(path):
    """path = 設定裡一層一層的鍵（tuple）。"""
    return tuple(path) in SECRET_KEYS or any(w in str(path[-1]).lower() for w in SECRET_WORDS)


def scrub(d, path=()):
    """設定 → 拿掉金鑰、通行碼、網址後的副本（那些鍵變成空字串）。"""
    out = {}
    for k, v in (d or {}).items():
        p = path + (k,)
        if isinstance(v, dict):
            out[k] = scrub(v, p)
        else:
            out[k] = "" if is_secret(p) else copy.deepcopy(v)
    return out


def merge(local, incoming, path=()):
    """匯入的設定合併到這台電腦的：金鑰那些鍵一律用這台電腦原本的。"""
    out = copy.deepcopy(local or {})
    for k, v in (incoming or {}).items():
        p = path + (k,)
        if is_secret(p):
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v, p)
        else:
            out[k] = copy.deepcopy(v)
    return out


def export(path, version=""):
    """打包到 path（.zip）→ 放進去的檔名清單。"""
    names = []
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST, json.dumps({"app": "Magic Tool", "version": version,
                                         "time": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False))
        z.writestr(SETTINGS, json.dumps(scrub(S.load_settings()), ensure_ascii=False, indent=1))
        names.append(SETTINGS)
        state = {k: v for k, v in S.load_gui_state().items() if k not in LOCAL_STATE}
        z.writestr(STATE, json.dumps(state, ensure_ascii=False, indent=1, default=str))
        names.append(STATE)
        for n in EXTRA:
            p = S.data_dir() / n
            if p.is_file() and p.stat().st_size <= MAX_BYTES:
                z.write(str(p), n)
                names.append(n)
    return names


def read(path):
    """讀一個匯出檔 → {檔名: 內容（dict / list）}；不是 Magic Tool 匯出的 → ValueError。"""
    try:
        with zipfile.ZipFile(path) as z:
            have = {i.filename: i for i in z.infolist()}
            if MANIFEST not in have:
                raise ValueError("這不是 Magic Tool 匯出的設定檔")
            out = {}
            for n in (SETTINGS, STATE) + EXTRA:
                if n in have and have[n].file_size <= MAX_BYTES:
                    out[n] = json.loads(z.read(n).decode("utf-8"))
            return out
    except (zipfile.BadZipFile, OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"讀不了這個檔：{e}")


def _backup(p):
    if os.path.isfile(p):
        try:
            os.replace(p, str(p) + ".bak")
        except OSError:
            pass


def apply(path):
    """匯入 → 寫回去的檔名清單。設定合併（金鑰留這台的）；介面狀態換成匯入的（視窗位置留這台的）。"""
    got = read(path)
    done = []
    if isinstance(got.get(SETTINGS), dict):
        S.save_settings(merge(S.load_settings(), got[SETTINGS]))
        done.append(SETTINGS)
    if isinstance(got.get(STATE), dict):
        old = S.load_gui_state()
        new = {k: v for k, v in got[STATE].items() if k not in LOCAL_STATE}
        new.update({k: old[k] for k in LOCAL_STATE if k in old})
        S.save_gui_state(new)
        done.append(STATE)
    for n in EXTRA:
        if n in got:
            p = str(S.data_dir() / n)
            _backup(p)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(got[n], f, ensure_ascii=False, indent=1)
            done.append(n)
    return done
