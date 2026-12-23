"""Documentation screenshots: PNG files that hold pixels and nothing about their origin."""

from __future__ import annotations

import zlib
from pathlib import PurePosixPath

# Screenshots are allowed under this directory only.
IMAGE_DIR = "docs"
_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# Chunks that may stay, with the fixed length of those that could otherwise carry text. EXIF, text,
# time and colour profile chunks can hold paths, user names, devices and places.
_CHUNKS = {b"IHDR": 13, b"PLTE": None, b"IDAT": None, b"IEND": 0}
_CHUNKS |= {b"sRGB": 1, b"gAMA": 4, b"pHYs": 9}
# Samples per pixel of each colour type, and a bound on what is unpacked.
_SAMPLES = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_MAX_PIXELS = 40_000_000


def is_screenshot(path: str) -> bool:
    """True for a path that is checked as an image instead of as text."""
    parts = PurePosixPath(path).parts
    return parts[0] == IMAGE_DIR and parts[-1].endswith(".png")


def png_problems(data: bytes) -> list[str]:
    """Return the rules that a PNG file breaks."""
    if not data.startswith(_SIGNATURE):
        return ["image-format"]
    position = len(_SIGNATURE)
    seen: set[bytes] = set()
    header = b""
    packed = bytearray()
    while position + 12 <= len(data):
        length = int.from_bytes(data[position : position + 4])
        kind = data[position + 4 : position + 8]
        body = data[position + 8 : position + 8 + length]
        crc = data[position + 8 + length : position + 12 + length]
        position += 12 + length
        if kind not in _CHUNKS or _CHUNKS[kind] not in (None, length):
            return ["image-metadata"]
        if position > len(data) or crc != zlib.crc32(kind + body).to_bytes(4):
            return ["image-format"]
        # A repeated chunk is read by no viewer, and a palette belongs to indexed colour only.
        if kind != b"IDAT" and kind in seen:
            return ["image-metadata"]
        if kind == b"PLTE" and (header[9:10] != b"\x03" or length % 3 or length > 768):
            return ["image-metadata"]
        seen.add(kind)
        if kind == b"IHDR":
            header = body
        elif kind == b"IDAT":
            packed += body
        elif kind == b"IEND":
            # Bytes after the end are shown by no viewer, so they could hold anything.
            if position != len(data):
                return ["image-metadata"]
            return _pixel_problems(header, bytes(packed))
    return ["image-format"]


def _pixel_problems(header: bytes, packed: bytes) -> list[str]:
    """The image data must be the pixels of the header and nothing else."""
    if len(header) != 13 or header[9] not in _SAMPLES or header[12]:
        return ["image-format"]
    width, height = int.from_bytes(header[:4]), int.from_bytes(header[4:8])
    if not 0 < width * height <= _MAX_PIXELS or header[8] not in (1, 2, 4, 8, 16):
        return ["image-format"]
    size = height * (1 + (width * header[8] * _SAMPLES[header[9]] + 7) // 8)
    stream = zlib.decompressobj()
    try:
        pixels = stream.decompress(packed, size + 1)
    except zlib.error:
        return ["image-format"]
    if len(pixels) != size or not stream.eof or stream.unused_data:
        return ["image-metadata"]
    return []
