"""テニスボールのアイコン(assets/tennis_ball.ico と .png)を標準ライブラリだけで生成する。"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
SIZES = [16, 24, 32, 48, 64, 256]
SS = 4  # アンチエイリアス用のサブサンプル数

BALL = (204, 232, 52)
SHADE = (150, 190, 30)
SEAM = (255, 255, 255)
EDGE = (110, 140, 20)


def _seam_distance(x: float, y: float) -> float:
    """縫い目(左右から中心へ向かう 2 本の弧)までの距離。座標は -1..1。"""
    best = 9.0
    for cx in (-1.35, 1.35):
        r = 0.95
        best = min(best, abs(math.hypot(x - cx, y) - r))
    return best


def _pixel(x: float, y: float) -> tuple[float, float, float, float] | None:
    d = math.hypot(x, y)
    if d > 1.0:
        return None
    if d > 0.93:
        return (*EDGE, 255)
    if _seam_distance(x, y) < 0.075:
        return (*SEAM, 255)
    # 左上から光が当たる陰影
    t = max(0.0, min(1.0, (x + y) * 0.35 + d * 0.35))
    rgb = tuple(b + (s - b) * t for b, s in zip(BALL, SHADE))
    return (*rgb, 255)


def render(size: int) -> bytes:
    rows = []
    n = size * SS
    for py in range(size):
        row = bytearray([0])  # PNG フィルタ: なし
        for px in range(size):
            acc = [0.0, 0.0, 0.0, 0.0]
            for sy in range(SS):
                for sx in range(SS):
                    x = ((px * SS + sx + 0.5) / n) * 2 - 1
                    y = ((py * SS + sy + 0.5) / n) * 2 - 1
                    c = _pixel(x * 1.04, y * 1.04)
                    if c:
                        a = c[3] / 255
                        for i in range(3):
                            acc[i] += c[i] * a
                        acc[3] += a
            k = SS * SS
            alpha = acc[3] / k
            if acc[3]:
                rgb = [int(acc[i] / acc[3]) for i in range(3)]
            else:
                rgb = [0, 0, 0]
            row += bytes([*rgb, int(alpha * 255)])
        rows.append(bytes(row))
    return _png(size, b"".join(rows))


def _png(size: int, raw: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def write_ico(images: dict[int, bytes], path: Path) -> None:
    header = struct.pack("<HHH", 0, 1, len(images))
    entries, data = b"", b""
    offset = 6 + 16 * len(images)
    for size, png in images.items():
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset + len(data))
        data += png
    path.write_bytes(header + entries + data)


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    images = {s: render(s) for s in SIZES}
    write_ico(images, ASSETS / "tennis_ball.ico")
    (ASSETS / "tennis_ball.png").write_bytes(images[64])
    print("wrote", ASSETS / "tennis_ball.ico")


if __name__ == "__main__":
    main()
