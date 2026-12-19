"""A labelled stand-in for a keyframe that was simulated, not generated.

A flat PNG with the requested aspect ratio, so a planned clip can name it as
its first frame and be compiled and priced exactly as it would be for real.
"""

import struct
import zlib

_LONG_SIDE = 320
_COLOR = (38, 38, 34)


def placeholder_png(aspect_ratio: str) -> tuple[bytes, int, int]:
    width_part, _, height_part = aspect_ratio.partition(":")
    ratio = int(width_part) / int(height_part)
    if ratio >= 1:
        width, height = _LONG_SIDE, max(1, round(_LONG_SIDE / ratio))
    else:
        width, height = max(1, round(_LONG_SIDE * ratio)), _LONG_SIDE
    row = b"\x00" + bytes(_COLOR) * width
    pixels = zlib.compress(row * height, 9)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", pixels)
    return png + _chunk(b"IEND", b""), width, height


def _chunk(kind: bytes, data: bytes) -> bytes:
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
