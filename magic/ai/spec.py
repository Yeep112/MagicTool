"""AI 可以用的工具（MCP tools）：名稱、需要的權限、說明、參數格式。

權限（定案）：
‧ 擁有者的電腦（發佈私鑰對得上，見 ownerkey.py；只有 .git 不算，v0.113.0）：可以看、可以操作，
  也能讀雲端測試結果、收到的審查建議和診斷紀錄。
‧ 其他人的電腦：只能看（畫面、自己的參數、結果和資料），用來回答問題、給建議；完全不能改。

說明用英文為主（AI 讀得最準），重要的地方附中文；介面上給人看的說明在 magic/gui/ai_link.py。
"""
from __future__ import annotations

OFF, READ, ASK, OPERATE = "off", "read", "ask", "operate"
LEVELS = (OFF, READ, ASK, OPERATE)
LEVEL_TEXT = {OFF: "關閉", READ: "只能看", ASK: "可以修改（每次先問我）", OPERATE: "可以修改（不用問）"}
LEVEL_SHORT = {OFF: "關閉", READ: "只能看", ASK: "每次先問", OPERATE: "可以修改"}
RANK = {OFF: 0, READ: 1, ASK: 2, OPERATE: 2}      # 每次先問 = 可以修改，只是每個修改先跳視窗問你

SERVER_NAME = "magic-tool"
INSTRUCTIONS = (
    "Magic Tool is a lab data-analysis app (PPMS, SQUID, Raman, AFM, etching records, sample fabrication, flake "
    "location) used by a graduate student. The user interface is in Traditional Chinese; answer the user in "
    "Traditional Chinese (繁體中文). Start with get_state and screenshot to see what the user sees. "
    "Parameters are text exactly as typed in the UI (e.g. T_range \"2, 12\"). "
    "The user decides the access level in Magic Tool (off / read-only / modify-but-ask-me-each-time / modify; "
    "modifying is possible only on the owner's computer — on other computers you can only look and advise). "
    "In ask-each-time mode Magic Tool shows the user a dialog for every change; if the user declines, accept it "
    "and do not retry the same change. If a tool says permission is missing, "
    "ask the user to change it in Magic Tool ⚙ 設定 → AI 連線 — never try to work around it. "
    "Changes you make to parameters can be undone by the user with Ctrl+Z. "
    "When giving advice, be concrete: which parameter to change, to what value, and why."
)


def is_owner():
    """擁有者的電腦 = 有「真的」發佈私鑰的那台（v0.113.0；以前看 .git，別人 clone 下來也有）。"""
    try:
        from . import ownerkey
        return ownerkey.verified() is True
    except Exception:
        return False


def levels_for(owner):
    return LEVELS if owner else (OFF, READ)


def cap(level, owner):
    """其他人的電腦最多「只能看」（設定檔被改過也一樣）。"""
    level = level if level in LEVELS else OFF
    return level if owner or level not in (ASK, OPERATE) else READ


def _obj(props=None, required=()):
    o = {"type": "object", "properties": props or {}, "additionalProperties": False}
    if required:
        o["required"] = list(required)
    return o


TOOLS = [
    {
        "name": "get_state",
        "level": READ,
        "title": "看目前的頁面、參數、結果",
        "description": (
            "Current state of Magic Tool: active page, available pages, selected analysis, every parameter "
            "(key, label, current text, kind, choices, default), the data folder and files (selected ones marked), "
            "whether a calculation is running, and the text result shown under the figure (Tc, peaks, warnings…). "
            "On the AFM page: file, measurement mode and the result. Call this first."),
        "inputSchema": _obj(),
    },
    {
        "name": "screenshot",
        "level": READ,
        "title": "截圖",
        "description": (
            "PNG image of what the user sees. target=\"window\" (default): the whole Magic Tool window; "
            "target=\"figure\": only the plot of the current page (sharper, always works even if the window is covered)."),
        "inputSchema": _obj({"target": {"type": "string", "enum": ["window", "figure"], "default": "window"}}),
    },
    {
        "name": "list_analyses",
        "level": READ,
        "title": "列出所有分析功能",
        "description": (
            "All analyses of every instrument page (PPMS, SQUID, Raman, Etching) with their parameters: key, label, "
            "kind, choices, default value and the help text shown to the user."),
        "inputSchema": _obj({"page": {"type": "string", "description": "Only this page (optional)"}}),
    },
    {
        "name": "get_data",
        "level": READ,
        "title": "看選的資料檔內容",
        "description": (
            "Contents of the data files selected on the current instrument page (the user's own data): columns, "
            "number of rows, min / max of every numeric column and an evenly spaced sample of rows "
            "(max_rows, default 40). Use it to check what was measured before giving advice."),
        "inputSchema": _obj({"max_rows": {"type": "integer", "minimum": 5, "maximum": 300, "default": 40}}),
    },
    {
        "name": "get_notes",
        "level": READ,
        "title": "看分析筆記",
        "description": (
            "The analysis notes (分析筆記) of the current page's data folder (file \"Magic Tool 筆記.md\" kept next to "
            "the data): newest first, each with time, author (\"我\" = the user, \"✱ AI\" = written by an AI), "
            "analysis, files, parameters and text. Read them before giving advice so you know what was already tried."),
        "inputSchema": _obj({"limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 30}}),
    },
    {
        "name": "get_ci_results",
        "level": READ,
        "owner": True,
        "title": "雲端測試結果、收到的審查建議",
        "description": (
            "Owner's computer only. GitHub Actions results (Windows / Mac / Linux, old-PC, 125% / 150% scaling) of the "
            "pending update and of main, with the error messages of failed jobs, plus the suggestions received on "
            "the pending → main pull request (AI code review, comments). Publishing is still done only by the user "
            "(收更新.bat)."),
        "inputSchema": _obj(),
    },
    {
        "name": "get_diagnostics",
        "level": READ,
        "owner": True,
        "title": "診斷紀錄",
        "description": (
            "Owner's computer only. Environment (versions, PC), the end of error.log / crash.log / app.log / "
            "stall.log (freezes) / receive.log, the last 收更新 result, failed self-test notes and recent "
            "performance history. Spreadsheet URLs and tokens are masked."),
        "inputSchema": _obj(),
    },
    {
        "name": "switch_page",
        "level": OPERATE,
        "title": "切換頁面",
        "description": "Switch to a page: Samples, Flake, Etching, AFM, PPMS, SQUID, Raman.",
        "inputSchema": _obj({"page": {"type": "string"}}, ["page"]),
    },
    {
        "name": "select_analysis",
        "level": OPERATE,
        "title": "選分析功能",
        "description": "Select an analysis on the current instrument page by its name (see get_state / list_analyses).",
        "inputSchema": _obj({"name": {"type": "string"}}, ["name"]),
    },
    {
        "name": "set_params",
        "level": OPERATE,
        "title": "改參數",
        "description": (
            "Set parameters of the selected analysis, as UI text: {\"T_range\": \"2, 12\", \"method\": \"10–90%\"}. "
            "Booleans as true/false. Choices must be one of the listed choices. Returns what changed and any field "
            "with an invalid format. The user can undo with Ctrl+Z. Does not plot by itself unless auto-redraw is on; "
            "call run_analysis to get the new result."),
        "inputSchema": _obj({"params": {"type": "object"}}, ["params"]),
    },
    {
        "name": "select_files",
        "level": OPERATE,
        "title": "選資料檔",
        "description": (
            "Select data files in the current folder of the instrument page by file name (as listed by get_state), "
            "or all=true for every file."),
        "inputSchema": _obj({"names": {"type": "array", "items": {"type": "string"}}, "all": {"type": "boolean"}}),
    },
    {
        "name": "run_analysis",
        "level": OPERATE,
        "title": "繪圖（執行分析）",
        "description": (
            "Run the selected analysis on the selected files (same as the ▶ 繪圖 button), wait until it finishes and "
            "return the text result; include_figure=true (default) also returns the plot as an image."),
        "inputSchema": _obj({"include_figure": {"type": "boolean", "default": True}}),
    },
    {
        "name": "export_result",
        "level": OPERATE,
        "title": "匯出結果",
        "description": (
            "Export the current result (figure, tables, result.json, 方法.txt) to the user's output folder "
            "(never into the raw-data folder). Returns the folder path."),
        "inputSchema": _obj(),
    },
    {
        "name": "open_demo_data",
        "level": OPERATE,
        "title": "開範例資料",
        "description": "Generate the built-in synthetic demo data (not real measurements) and open it on every page.",
        "inputSchema": _obj(),
    },
    {
        "name": "afm_measure",
        "level": OPERATE,
        "title": "AFM 量測",
        "description": (
            "On the AFM page: choose the measurement mode (line = line profile / step height, boxes = platform boxes, "
            "map = thickness map, rect = histogram of a box, rough = ISO roughness and grains) and, for line mode, "
            "the line end points in µm [[x0, y0], [x1, y1]] (origin top-left). Returns the result text."),
        "inputSchema": _obj({
            "mode": {"type": "string", "enum": ["line", "boxes", "map", "rect", "rough"]},
            "line_um": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
        }),
    },
    {
        "name": "flake_photos",
        "level": READ,
        "title": "Flake：照片清單與對位狀態",
        "description": (
            "Flake page (OM photos on the device layout): every photo, highest magnification first, with index, name, "
            "aligned or not, µm/pixel, how it was aligned (method, matched markers, RMS µm, score, reference photo), "
            "whether the alignment is unreliable (shape match only, no markers — grid-like markers can match the wrong "
            "cell), which one is current / selected, and the auto-align status text. Works in the background."),
        "inputSchema": _obj(),
    },
    {
        "name": "flake_photo_action",
        "level": OPERATE,
        "title": "Flake：照片操作（選取、自動對位、下一個可能、精修、縮放）",
        "description": (
            "Flake page, one photo (photo = index or name from flake_photos): "
            "select = make it the current photo and select it on the canvas; "
            "auto_align = ⊛ auto-align this photo (registers to already-aligned photos first, then shape match); "
            "next_candidate = switch to the next alignment possibility; refine = ◎ refine with all markers; "
            "zoom_photo = zoom the canvas to this photo; zoom_all = show everything. Waits for background work and "
            "returns the photo list and the status text. Runs without taking over the user's screen."),
        "inputSchema": _obj({
            "action": {"type": "string",
                       "enum": ["select", "auto_align", "next_candidate", "refine", "zoom_photo", "zoom_all"]},
            "photo": {"type": ["integer", "string"]},
        }, ["action"]),
    },
    {
        "name": "add_note",
        "level": OPERATE,
        "title": "寫進分析筆記（標成 AI 寫的）",
        "description": (
            "Save a suggestion or finding into the analysis notes of the current page's data folder, marked as written "
            "by AI (✱ AI), together with the current analysis, files and parameters. Write it in Traditional Chinese, "
            "short and concrete (what you saw, which parameter to change to what, why). attach_figure=true also saves "
            "the current plot next to the notes. Only add a note when the user asks you to save / note something."),
        "inputSchema": _obj({"text": {"type": "string", "minLength": 1, "maxLength": 4000},
                             "attach_figure": {"type": "boolean", "default": False}}, ["text"]),
    },
]

BY_NAME = {t["name"]: t for t in TOOLS}


def owner_only(t):
    return bool(t.get("owner")) or t["level"] == OPERATE


def allowed(tool, level, owner):
    """這個工具現在能不能用：權限夠、而且不是只有擁有者能用的（或這台就是擁有者的電腦）。"""
    t = BY_NAME.get(tool)
    if t is None:
        return False
    level = cap(level, owner)
    if owner_only(t) and not owner:
        return False
    return RANK.get(level, 0) >= RANK[t["level"]] > 0


def mcp_tools(owner):
    """MCP 的 tools/list：其他人的電腦不列出只有擁有者能用的工具。"""
    out = []
    for t in TOOLS:
        if owner_only(t) and not owner:
            continue
        out.append({"name": t["name"], "title": t["title"], "description": t["description"],
                    "inputSchema": t["inputSchema"],
                    "annotations": {"readOnlyHint": t["level"] == READ, "destructiveHint": False,
                                    "openWorldHint": False}})
    return out
