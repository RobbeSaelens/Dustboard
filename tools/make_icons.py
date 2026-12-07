"""Draws the Dustboard app icons (PNG) from the shapes in dustboard/static/logo.svg, standard library only.

    python tools/make_icons.py

Writes dustboard/static/icons/. The PNGs are committed, so this only has to run when the logo changes.
Every shape is a signed distance function, so edges are smooth without any image library.
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "dustboard" / "static" / "icons"
BG = (0x17, 0x17, 0x18)


def rrect(x, y, w, h, r):
    cx, cy, hx, hy = x + w / 2, y + h / 2, w / 2 - r, h / 2 - r

    def d(px, py):
        qx, qy = abs(px - cx) - hx, abs(py - cy) - hy
        return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r
    return d


def disc(cx, cy, r):
    return lambda px, py: math.hypot(px - cx, py - cy) - r


def ring(cx, cy, r, width):
    return lambda px, py: abs(math.hypot(px - cx, py - cy) - r) - width / 2


def top_arc(cx, cy, r, width):
    """The upper half of a circle drawn as a stroke with round ends."""
    def d(px, py):
        dx, dy = px - cx, py - cy
        if dy <= 0:
            return abs(math.hypot(dx, dy) - r) - width / 2
        return min(math.hypot(dx - r, dy), math.hypot(dx + r, dy)) - width / 2
    return d


def hexcolor(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


# (distance function, colour, opacity), drawn in this order, in the 96 x 96 space of logo.svg
SHAPES = [
    (rrect(20, 20, 34, 56, 9), hexcolor("#2c2c2f"), 1),
    (rrect(58, 20, 18, 26, 7), hexcolor("#F2B25C"), 1),
    (rrect(58, 50, 18, 26, 7), hexcolor("#3a3a3e"), 1),
    (disc(37, 45, 11), BG, 1),
    (ring(37, 45, 11, 1.5), hexcolor("#4a4a4f"), 1),
    (top_arc(37, 45, 11, 3), hexcolor("#F2B25C"), 1),
    (disc(37, 45, 2.2), hexcolor("#F2B25C"), 1),
    (disc(31, 64, 1.6), hexcolor("#4a4a4f"), 1),
    (disc(38, 67, 1.2), hexcolor("#4a4a4f"), .7),
    (disc(44, 63, 1), hexcolor("#4a4a4f"), .5),
]
TILE = rrect(0, 0, 96, 96, 22)


def render(size: int, rounded: bool, scale: float) -> bytes:
    """scale < 1 leaves a margin of background around the logo (for maskable and iPhone icons)."""
    k = size / 96 * scale
    rows = []
    for py in range(size):
        row = bytearray([0])
        for px in range(size):
            ux = 48 + ((px + .5) / size * 96 - 48) / scale
            uy = 48 + ((py + .5) / size * 96 - 48) / scale
            alpha = min(1.0, max(0.0, .5 - TILE(ux, uy) * k)) if rounded else 1.0
            col = list(BG)
            for dist, colour, opacity in SHAPES:
                cov = min(1.0, max(0.0, .5 - dist(ux, uy) * k)) * opacity
                if cov > 0:
                    col = [c * (1 - cov) + n * cov for c, n in zip(col, colour, strict=True)]
            row += bytes([round(col[0]), round(col[1]), round(col[2]), round(alpha * 255)])
        rows.append(bytes(row))
    return png(size, size, b"".join(rows))


def png(w: int, h: int, raw: bytes) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


ICONS = {
    "icon-192.png": (192, True, 1.0),
    "icon-512.png": (512, True, 1.0),
    "maskable-512.png": (512, False, .7),       # the OS crops this one, so the logo stays inside the safe circle
    "apple-touch-icon.png": (180, False, .84),  # iOS wants a full square with no transparency
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (size, rounded, scale) in ICONS.items():
        (OUT / name).write_bytes(render(size, rounded, scale))
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
