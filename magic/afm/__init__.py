"""AFM 影像（v0.10）：直接讀 Park Systems SmartScan 的 TIFF 與 Gwyddion 的 .gwy，
平面校正 → 逐行校正 → 遮罩 → 去刮痕 → 歸零（每一步都可以手動調），量 line profile、台階高度、厚度直方圖、粗糙度。
（不內嵌 Gwyddion：需要時用「在 Gwyddion 開啟」。）
"""
from .io import Image, read  # noqa: F401
