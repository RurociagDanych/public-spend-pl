"""Documentation screenshots: PNG files that hold pixels and nothing about their origin."""

from __future__ import annotations

from pathlib import PurePosixPath

# Screenshots are allowed under this directory only.
IMAGE_DIR = "docs"
_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# Chunks that may stay, with the fixed length of those that could otherwise carry text. EXIF, text,
# time and colour profile chunks can hold paths, user names, devices and places.
_CHUNKS = {b"IHDR": 13, b"PLTE": None, b"IDAT": None, b"IEND": 0}
_CHUNKS |= {b"sRGB": 1, b"gAMA": 4, b"pHYs": 9}


def is_screenshot(path: str) -> bool:
    """True for a path that is checked as an image instead of as text."""
    parts = PurePosixPath(path).parts
    return parts[0] == IMAGE_DIR and parts[-1].endswith(".png")


def png_problems(data: bytes) -> list[str]:
    """Return the rules that a PNG file breaks."""
    if not data.startswith(_SIGNATURE):
        return ["image-format"]
    position = len(_SIGNATURE)
    while position + 12 <= len(data):
        length = int.from_bytes(data[position : position + 4])
        kind = data[position + 4 : position + 8]
        position += 12 + length
        if kind not in _CHUNKS or _CHUNKS[kind] not in (None, length):
            return ["image-metadata"]
        if kind == b"IEND":
            # Bytes after the end are shown by no viewer, so they could hold anything.
            return [] if position == len(data) else ["image-metadata"]
    return ["image-format"]
