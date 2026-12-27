"""Generate assets/janitor.ico (and a PNG preview) with zero dependencies.

Draws a rounded-gradient app tile with a white "arrow into tray" glyph using
signed-distance fields and 3x3 supersampling for clean edges.
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ASSETS = Path(__file__).resolve().parent
SIZES = [16, 24, 32, 48, 64, 256]

TOP = (96, 165, 250)      # light blue (top-left)
BOTTOM = (37, 99, 235)    # deep blue (bottom-right)
WHITE = (255, 255, 255)


def _round_box(x: float, y: float, cx: float, cy: float, hw: float, hh: float, r: float) -> float:
    dx = abs(x - cx) - (hw - r)
    dy = abs(y - cy) - (hh - r)
    outside = math.hypot(max(dx, 0.0), max(dy, 0.0))
    inside = min(max(dx, dy), 0.0)
    return outside + inside - r


def _inside_glyph(x: float, y: float) -> bool:
    # Arrow stem
    if _round_box(x, y, 0.5, 0.365, 0.052, 0.155, 0.03) < 0:
        return True
    # Arrow head (triangle pointing down)
    y_top, y_tip, half = 0.468, 0.672, 0.178
    if y_top <= y <= y_tip and abs(x - 0.5) <= half * (y_tip - y) / (y_tip - y_top):
        return True
    # Tray: bottom bar + two side walls
    if _round_box(x, y, 0.5, 0.812, 0.30, 0.044, 0.04) < 0:
        return True
    if _round_box(x, y, 0.232, 0.742, 0.044, 0.085, 0.04) < 0:
        return True
    if _round_box(x, y, 0.768, 0.742, 0.044, 0.085, 0.04) < 0:
        return True
    return False


def render(size: int, ss: int = 3) -> bytes:
    """Return raw RGBA rows (top to bottom) for one icon size."""
    out = bytearray(size * size * 4)
    total = ss * ss
    for py in range(size):
        for px in range(size):
            acc_r = acc_g = acc_b = acc_a = 0.0
            for sy in range(ss):
                y = (py + (sy + 0.5) / ss) / size
                for sx in range(ss):
                    x = (px + (sx + 0.5) / ss) / size
                    if _round_box(x, y, 0.5, 0.5, 0.5, 0.5, 0.225) >= 0:
                        continue
                    if _inside_glyph(x, y):
                        r, g, b = WHITE
                        # keep glyph color fixed; alpha handled below
                    else:
                        t = max(0.0, min(1.0, 0.7 * y + 0.3 * x))
                        r = TOP[0] + (BOTTOM[0] - TOP[0]) * t
                        g = TOP[1] + (BOTTOM[1] - TOP[1]) * t
                        b = TOP[2] + (BOTTOM[2] - TOP[2]) * t
                    acc_r += r
                    acc_g += g
                    acc_b += b
                    acc_a += 1.0
            if acc_a == 0:
                continue
            i = (py * size + px) * 4
            out[i] = int(round(acc_r / acc_a))
            out[i + 1] = int(round(acc_g / acc_a))
            out[i + 2] = int(round(acc_b / acc_a))
            out[i + 3] = int(round(255 * acc_a / total))
    return bytes(out)


def png_bytes(size: int, rgba: bytes) -> bytes:
    rows = b"".join(b"\x00" + rgba[y * size * 4:(y + 1) * size * 4] for y in range(size))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows, 9))
        + chunk(b"IEND", b"")
    )


def write_ico(path: Path, images: list[tuple[int, bytes]]) -> None:
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = [], []
    for size, data in images:
        dim = 0 if size >= 256 else size
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
        blobs.append(data)
        offset += len(data)
    path.write_bytes(header + b"".join(entries) + b"".join(blobs))


def main() -> None:
    images = []
    for size in SIZES:
        rgba = render(size)
        images.append((size, png_bytes(size, rgba)))
        if size == 256:
            (ASSETS / "icon_preview.png").write_bytes(images[-1][1])
        print(f"rendered {size}x{size}")
    write_ico(ASSETS / "janitor.ico", images)
    print(f"wrote {ASSETS / 'janitor.ico'}")


if __name__ == "__main__":
    main()
