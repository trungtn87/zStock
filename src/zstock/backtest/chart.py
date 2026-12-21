"""Vẽ biểu đồ đường vốn PNG nhẹ thuần Python (chỉ dùng `struct` và `zlib`)."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

# Font bitmap 3x5 tối giản cho nhãn số & chữ in hoa ASCII
_FONT_3X5: dict[str, list[str]] = {
    "0": ["111", "101", "101", "101", "111"],
    "1": ["010", "110", "010", "010", "111"],
    "2": ["111", "001", "111", "100", "111"],
    "3": ["111", "001", "111", "001", "111"],
    "4": ["101", "101", "111", "001", "001"],
    "5": ["111", "100", "111", "001", "111"],
    "6": ["111", "100", "111", "101", "111"],
    "7": ["111", "001", "001", "010", "010"],
    "8": ["111", "101", "111", "101", "111"],
    "9": ["111", "101", "111", "001", "111"],
    "-": ["000", "000", "111", "000", "000"],
    ".": ["000", "000", "000", "000", "010"],
    "%": ["101", "001", "010", "100", "101"],
    " ": ["000", "000", "000", "000", "000"],
    "+": ["000", "010", "111", "010", "000"],
    "/": ["001", "001", "010", "100", "100"],
    "(": ["010", "100", "100", "100", "010"],
    ")": ["010", "001", "001", "001", "010"],
    ":": ["000", "010", "000", "010", "000"],
    "A": ["010", "101", "111", "101", "101"],
    "B": ["110", "101", "110", "101", "110"],
    "C": ["111", "100", "100", "100", "111"],
    "D": ["110", "101", "101", "101", "110"],
    "E": ["111", "100", "110", "100", "111"],
    "F": ["111", "100", "110", "100", "100"],
    "G": ["111", "100", "101", "101", "111"],
    "H": ["101", "101", "111", "101", "101"],
    "I": ["111", "010", "010", "010", "111"],
    "K": ["101", "101", "110", "101", "101"],
    "L": ["100", "100", "100", "100", "111"],
    "M": ["101", "111", "111", "101", "101"],
    "N": ["111", "101", "101", "101", "101"],
    "O": ["111", "101", "101", "101", "111"],
    "P": ["111", "101", "111", "100", "100"],
    "Q": ["111", "101", "101", "111", "001"],
    "R": ["111", "101", "110", "101", "101"],
    "S": ["111", "100", "111", "001", "111"],
    "T": ["111", "010", "010", "010", "010"],
    "U": ["101", "101", "101", "101", "111"],
    "V": ["101", "101", "101", "101", "010"],
    "W": ["101", "101", "111", "111", "101"],
    "X": ["101", "101", "010", "101", "101"],
    "Y": ["101", "101", "010", "010", "010"],
    "Z": ["111", "001", "010", "100", "111"],
}


class _Canvas:
    def __init__(self, w: int, h: int, bg=(255, 255, 255)):
        self.w = w
        self.h = h
        self.buf = bytearray(bg * (w * h))

    def px(self, x: int, y: int, col: tuple[int, int, int]) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.buf[i] = col[0]
            self.buf[i + 1] = col[1]
            self.buf[i + 2] = col[2]

    def line(self, x0: int, y0: int, x1: int, y1: int, col: tuple[int, int, int], thick: int = 1) -> None:
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            for ox in range(thick):
                for oy in range(thick):
                    self.px(x0 + ox, y0 + oy, col)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def rect(self, x0: int, y0: int, x1: int, y1: int, col: tuple[int, int, int]) -> None:
        for y in range(max(0, y0), min(self.h, y1 + 1)):
            for x in range(max(0, x0), min(self.w, x1 + 1)):
                self.px(x, y, col)

    def text(self, x: int, y: int, s: str, col: tuple[int, int, int], scale: int = 2) -> None:
        cx = x
        for ch in s.upper():
            glyph = _FONT_3X5.get(ch, _FONT_3X5[" "])
            for ry, row in enumerate(glyph):
                for rx, bit in enumerate(row):
                    if bit == "1":
                        self.rect(cx + rx * scale, y + ry * scale, cx + (rx + 1) * scale - 1, y + (ry + 1) * scale - 1, col)
            cx += 4 * scale

    def save_png(self, path: Path) -> None:
        def chunk(tag: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        raw = bytearray()
        stride = self.w * 3
        for y in range(self.h):
            raw.append(0)
            raw.extend(self.buf[y * stride : (y + 1) * stride])
        ihdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        idat = zlib.compress(bytes(raw), level=6)
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png)


def ve_duong_von_png(
    dates: list[str],
    series: list[tuple[str, list[float], tuple[int, int, int]]],
    output_path: Path,
    title: str = "Z STOCK BACKTEST EQUITY CURVE (BASE=100)",
) -> None:
    """Vẽ biểu đồ đường vốn ra file PNG (thuần Python, không phụ thuộc thư viện ngoài)."""
    w, h = 1100, 560
    ml, mr, mt, mb = 78, 30, 62, 72
    pw, ph = w - ml - mr, h - mt - mb
    cv = _Canvas(w, h, bg=(252, 253, 255))

    all_vals = [v for _, vals, _ in series for v in vals]
    if not dates or not all_vals:
        cv.text(40, 40, "NO DATA", (180, 40, 40), scale=3)
        cv.save_png(output_path)
        return

    ymin = min(all_vals)
    ymax = max(all_vals)
    pad = max(2.0, (ymax - ymin) * 0.08)
    ymin -= pad
    ymax += pad
    if ymax <= ymin:
        ymax = ymin + 10.0

    # Grid & Y labels
    grid_col = (224, 230, 238)
    axis_col = (70, 80, 95)
    for k in range(6):
        frac = k / 5.0
        yv = ymin + frac * (ymax - ymin)
        py = mt + int((1.0 - frac) * ph)
        cv.line(ml, py, w - mr, py, grid_col, thick=1)
        cv.text(12, py - 5, f"{yv:6.1f}", axis_col, scale=2)

    # X labels (start, 4 middle, end)
    n = len(dates)
    for k in range(6):
        idx = min(n - 1, int(k / 5.0 * (n - 1)))
        px = ml + int(idx / max(1, n - 1) * pw)
        cv.line(px, mt, px, mt + ph, grid_col, thick=1)
        cv.text(max(ml - 20, px - 28), mt + ph + 12, dates[idx][:7], axis_col, scale=1)

    # Axes frame
    cv.line(ml, mt, ml, mt + ph, axis_col, thick=2)
    cv.line(ml, mt + ph, w - mr, mt + ph, axis_col, thick=2)

    # Plot series
    for _, vals, col in series:
        m = min(len(vals), n)
        if m < 2:
            continue
        pts = []
        for i in range(m):
            px = ml + int(i / max(1, n - 1) * pw)
            py = mt + int((1.0 - (vals[i] - ymin) / (ymax - ymin)) * ph)
            pts.append((px, py))
        for i in range(len(pts) - 1):
            cv.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], col, thick=2)

    # Title
    cv.text(ml, 18, title, (25, 35, 50), scale=2)

    # Legend at bottom
    lx = ml
    ly = h - 30
    for label, vals, col in series:
        last_v = vals[-1] if vals else 0.0
        cv.rect(lx, ly, lx + 16, ly + 10, col)
        txt = f"{label} {last_v:.1f}"
        cv.text(lx + 22, ly, txt, (35, 45, 60), scale=2)
        lx += 22 + len(txt) * 8 + 26

    cv.save_png(output_path)
