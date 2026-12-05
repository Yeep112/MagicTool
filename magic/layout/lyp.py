"""KLayout 的圖層樣式檔（.lyp）讀寫（v0.41）。不碰 Tk。

讀：每一層的顏色、花紋、外框線寬、線型、名稱、顯示與否、群組（<group-members>）→ 圖層表的 entry。
寫：圖層表 → .lyp（KLayout 開設計檔時「File → Load Layer Properties」就是一樣的顏色）。
花紋只對得上大概（KLayout 有 40 多種點陣花紋；這裡 8 種），存出去再讀回來會是同一種。
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

# KLayout 內建點陣花紋（dither pattern）編號 ↔ 這裡的花紋
TO_KLAYOUT = {"solid": "I0", "none": "I1", "dots": "I2", "hatch": "I4", "back": "I8", "cross": "I12",
              "grid": "I14", "horiz": "I24", "vert": "I25"}
_FROM = {"I0": "solid", "I1": "none", "I2": "dots", "I3": "dots", "I4": "hatch", "I5": "hatch", "I6": "hatch",
         "I7": "hatch", "I8": "back", "I9": "back", "I10": "back", "I11": "back", "I12": "cross", "I13": "cross",
         "I14": "grid", "I15": "cross", "I16": "grid", "I24": "horiz", "I25": "vert"}
TO_STYLE = {"solid": "", "dash": "I4", "dot": "I2"}
_FROM_STYLE = {"": "solid", "I0": "solid", "I1": "dot", "I2": "dot", "I3": "dash", "I4": "dash", "I5": "dash"}


def _color(text, default="#888888"):
    t = str(text or "").strip()
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", t)
    if m:
        return "#" + m.group(1).lower()
    m = re.fullmatch(r"#?([0-9a-fA-F]{8})", t)                 # #aarrggbb
    if m:
        return "#" + m.group(1)[2:].lower()
    return default


def _source(text):
    """「1/0@1」、「1/0」、「LC 11/11@1」→ (layer, datatype) 或 None。"""
    m = re.search(r"(\d+)\s*/\s*(\d+)", str(text or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def _props(node, group=None):
    out = []
    members = node.findall("group-members")
    if members:
        nm = (node.findtext("name") or "").strip() or None
        for m in members:
            out += _props(m, nm or group)
        return out
    src = _source(node.findtext("source"))
    if src is None:
        return out
    fill = _color(node.findtext("fill-color"), "#888888")
    frame = _color(node.findtext("frame-color"), fill)
    dither = (node.findtext("dither-pattern") or "I0").strip()
    style = (node.findtext("line-style") or "").strip()
    try:
        width = int(float(node.findtext("width") or 1))
    except ValueError:
        width = 1
    name = (node.findtext("name") or "").strip()
    name = re.sub(r"\s*\d+\s*/\s*\d+\s*(@\d+)?\s*$", "", name).strip()       # 「LC 11/11」只留名稱
    e = {"layer": src[0], "datatype": src[1], "name": name, "color": frame, "color_custom": True,
         "pattern": _FROM.get(dither, "solid"), "width": max(1, min(4, width or 1)),
         "line": _FROM_STYLE.get(style, "solid"),
         "visible": (node.findtext("visible") or "true").strip().lower() != "false"}
    if fill != frame:
        e["fill_color"] = fill
    if group:
        e["group"] = group
    out.append(e)
    return out


def read(path):
    """→ [entry]（照檔案裡的順序）。讀不懂丟 ValueError。"""
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as ex:
        raise ValueError(f"讀不了 .lyp：{ex}") from ex
    if root.tag != "layer-properties":
        raise ValueError("這不是 KLayout 的圖層樣式檔（.lyp）")
    out = []
    for p in root.findall("properties"):
        out += _props(p)
    if not out:
        raise ValueError(".lyp 裡沒有圖層")
    return out


def _sub(parent, tag, text):
    el = ET.SubElement(parent, tag)
    el.text = str(text)
    return el


def _one(parent, e, tag="properties"):
    p = ET.SubElement(parent, tag)
    col = e.get("color", "#888888")
    _sub(p, "frame-color", col)
    _sub(p, "fill-color", e.get("fill_color", col))
    _sub(p, "frame-brightness", 0)
    _sub(p, "fill-brightness", 0)
    _sub(p, "dither-pattern", TO_KLAYOUT.get(e.get("pattern") or "solid", "I0"))
    _sub(p, "line-style", TO_STYLE.get(e.get("line") or "solid", ""))
    _sub(p, "valid", "true")
    _sub(p, "visible", "false" if e.get("visible") is False else "true")
    _sub(p, "transparent", "false")
    _sub(p, "width", int(e.get("width", 1) or 1))
    _sub(p, "marked", "false")
    _sub(p, "xfill", "false")
    _sub(p, "animation", 0)
    nm = str(e.get("name") or "").strip()
    _sub(p, "name", f"{nm} {e['layer']}/{e['datatype']}".strip())
    _sub(p, "source", f"{e['layer']}/{e['datatype']}@1")
    return p


def write(path, entries):
    """圖層表 → .lyp。有群組的放在 <group-members> 裡（KLayout 會顯示成可以收起來的一組）。→ path"""
    root = ET.Element("layer-properties")
    done = set()
    for e in entries:
        g = e.get("group")
        if not g:
            _one(root, e)
            continue
        if g in done:
            continue
        done.add(g)
        gp = ET.SubElement(root, "properties")
        _sub(gp, "frame-color", "")
        _sub(gp, "fill-color", "")
        _sub(gp, "valid", "true")
        _sub(gp, "visible", "true")
        _sub(gp, "name", g)
        _sub(gp, "source", "*/*@*")
        for m in entries:
            if m.get("group") == g:
                _one(gp, m, "group-members")
    ET.indent(root, space=" ") if hasattr(ET, "indent") else None
    data = ET.tostring(root, encoding="unicode")
    with open(path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="utf-8"?>\n' + data + "\n")
    return path
