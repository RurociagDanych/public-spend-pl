import struct
import zlib

import pytest

from gates import checks
from gates.git import Entry


def chunk(kind: bytes, data: bytes = b"") -> bytes:
    crc = struct.pack(">I", zlib.crc32(kind + data))
    return struct.pack(">I", len(data)) + kind + data + crc


def png(*extra: bytes) -> bytes:
    """A one pixel grey image with ``extra`` chunks after its header."""
    header = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
    pixels = chunk(b"IDAT", zlib.compress(b"\0\0"))
    return b"\x89PNG\r\n\x1a\n" + header + b"".join(extra) + pixels + chunk(b"IEND")


def rules(path: str, data: bytes) -> list[str]:
    return checks._file_rules(Entry("100644", "0" * 40, path), data)


def test_a_screenshot_without_metadata_is_allowed():
    assert rules("docs/images/page.png", png()) == []


@pytest.mark.parametrize(
    "data",
    [
        png(chunk(b"eXIf", b"MM")),
        png(chunk(b"tEXt", b"Author\0someone")),
        png(chunk(b"iTXt", b"XML:com.adobe.xmp\0")),
        png(chunk(b"tIME", bytes(7))),
        png(chunk(b"iCCP", b"name\0\0")),
        png(chunk(b"gAMA", b"free text here")),
        png() + b"trailing",
        png(chunk(b"PLTE", b"/ho" b"me/someone secret")),
        png(chunk(b"sRGB", b"a"), chunk(b"sRGB", b"b")),
        png(chunk(b"IDAT", zlib.compress(b"\0\0")), chunk(b"IDAT", b"text")),
    ],
)
def test_a_screenshot_with_metadata_is_refused(data):
    assert rules("docs/images/page.png", data) == ["image-metadata"]


def test_image_data_that_is_not_pixels_is_refused():
    start = png()[:33]
    end = chunk(b"IEND")
    assert rules("docs/a.png", start + chunk(b"IDAT", b"plain text") + end) == ["image-format"]
    hidden = chunk(b"IDAT", zlib.compress(b"\0\0") + b"plain text")
    assert rules("docs/a.png", start + hidden + end) == ["image-metadata"]


def test_images_elsewhere_or_in_another_format_are_refused():
    assert rules("public_spend/page.png", png()) == ["file-type", "binary"]
    assert rules("docs/page.png", b"\xff\xd8\xff\xe1Exif") == ["image-format"]
    assert rules("docs/page.jpg", b"\xff\xd8") == ["file-type", "binary"]
