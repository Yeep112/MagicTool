"""Flake 定位與電極設計（v0.10）：版圖讀寫（DXF R12 / GDSII）、三點對位、flake 輪廓、contact 與引線、自動繞線。

座標一律是 µm（設計圖的座標，和 KLayout 一樣：x 向右、y 向上）；匯出時 GDS 的資料庫單位是 1 nm。
這個套件不碰 tkinter，介面在 magic/gui/flake_page.py。
"""
