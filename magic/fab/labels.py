"""樣品 QR 標籤（A4 標籤紙）：左邊 QR、右邊編號與類型。QR 裡是文字（手機相機掃了就看得到），不用網路。"""
from __future__ import annotations

from ..core import qr


def label_text(s, rec):
    """QR 裡放的文字（手機掃出來看到的）：編號、類型、開始日期、專案。"""
    bits = [f"Magic Tool 樣品 {s['label']}", rec.get("type") or "", rec.get("start") or "", s.get("project") or ""]
    return "｜".join(b for b in bits if b)


def label_sheet(samples_recs, path, cols=3, rows=8):
    """A4 標籤紙（預設 3 × 8 = 24 格，每格 70 × 37 mm 左右）：左邊 QR、右邊編號與類型。存 PDF（向量）或 PNG。"""
    import numpy as np
    from matplotlib.figure import Figure
    W, H = 210 / 25.4, 297 / 25.4
    figs = []
    per = cols * rows
    for page_i in range(0, max(1, len(samples_recs)), per):
        fig = Figure(figsize=(W, H), dpi=100)
        chunk = samples_recs[page_i:page_i + per]
        mx, my = 0.04, 0.04
        cw, ch = (1 - 2 * mx) / cols, (1 - 2 * my) / rows
        for k, (s, rec) in enumerate(chunk):
            r, c = divmod(k, cols)
            x0, y0 = mx + c * cw, 1 - my - (r + 1) * ch
            m = np.array(qr.encode(label_text(s, rec)), float)
            qs = ch * 0.84
            ax = fig.add_axes([x0 + cw * 0.03, y0 + ch * 0.08, qs * H / W, qs])
            ax.imshow(1 - np.pad(m, 2), cmap="gray", vmin=0, vmax=1, interpolation="nearest")
            ax.set_axis_off()
            tx = x0 + cw * 0.06 + qs * H / W
            fig.text(tx, y0 + ch * 0.62, s["label"], fontsize=14, weight="bold", va="center")
            sub = " ".join(x for x in (rec.get("type") or "", (rec.get("start") or "").replace("-", "/")) if x)
            fig.text(tx, y0 + ch * 0.36, sub[:22], fontsize=7, va="center", color="#374151")
            if s.get("project"):
                fig.text(tx, y0 + ch * 0.18, str(s["project"])[:22], fontsize=6, va="center", color="#6b7280")
        figs.append(fig)
    if path.lower().endswith(".pdf"):
        from matplotlib.backends.backend_pdf import PdfPages
        with PdfPages(path) as pdf:
            for f in figs:
                pdf.savefig(f)
    else:
        figs[0].savefig(path, dpi=200)
    return path
