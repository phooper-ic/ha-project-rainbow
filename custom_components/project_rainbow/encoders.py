"""Encode a rendered poster for the printer: JPEG, PWG raster or PDF.

This module does not import Home Assistant.
"""

from __future__ import annotations

import io
import re
import struct

from PIL import Image

JPEG = "image/jpeg"
PWG_RASTER = "image/pwg-raster"
PDF = "application/pdf"

# Preferred order when a printer accepts more than one.
SUPPORTED_FORMATS = (JPEG, PWG_RASTER, PDF)


def choose_format(printer_formats: list[str], override: str | None = None) -> str | None:
    """The best format both sides support, or None."""
    if override and override in printer_formats and override in SUPPORTED_FORMATS:
        return override
    for fmt in SUPPORTED_FORMATS:
        if fmt in printer_formats:
            return fmt
    return None


def encode(image: Image.Image, fmt: str, dpi: int, media: str, quality: int = 4) -> bytes:
    """Encode ``image`` as ``fmt``."""
    if fmt == JPEG:
        return to_jpeg(image, dpi)
    if fmt == PWG_RASTER:
        return to_pwg_raster(image, dpi, media, quality)
    if fmt == PDF:
        return to_pdf(image, dpi)
    raise ValueError(f"Unsupported document format: {fmt}")


def to_jpeg(image: Image.Image, dpi: int) -> bytes:
    """Baseline JPEG, no chroma subsampling so text and colour edges stay crisp."""
    buf = io.BytesIO()
    image.convert("RGB").save(buf, "JPEG", quality=90, subsampling=0, dpi=(dpi, dpi),
                              progressive=False, optimize=True)
    return buf.getvalue()


def to_pdf(image: Image.Image, dpi: int) -> bytes:
    """Single-page PDF holding the raster at its real size."""
    buf = io.BytesIO()
    image.convert("RGB").save(buf, "PDF", resolution=float(dpi))
    return buf.getvalue()


# --- PWG raster (PWG 5102.4) -----------------------------------------------------

_HEADER_SIZE = 1796
_SRGB = 19  # cupsColorSpace / PwgRaster ColorSpace for sRGB
_RUNS = re.compile(rb"(.{3})\1*", re.S)  # maximal runs of identical 24-bit pixels


def _cstr(value: str, size: int = 64) -> bytes:
    return value.encode("ascii")[: size - 1].ljust(size, b"\0")


def _pwg_header(width: int, height: int, dpi: int, media: str, quality: int) -> bytes:
    page_w_pt = round(width * 72 / dpi)
    page_h_pt = round(height * 72 / dpi)
    h = bytearray(_HEADER_SIZE)
    h[0:64] = _cstr("PwgRaster")
    # MediaColor, MediaType, PrintContentOptimize left empty (64..255)

    def put(offset: int, *values: int) -> None:
        struct.pack_into(f">{len(values)}I", h, offset, *values)

    put(276, dpi, dpi)  # HWResolution
    put(340, 1)  # NumCopies
    put(352, page_w_pt, page_h_pt)  # PageSize (points)
    put(372, width, height)  # Width, Height (pixels)
    put(384, 8, 24, width * 3, 0, _SRGB)  # BitsPerColor, BitsPerPixel, BytesPerLine, ColorOrder, ColorSpace
    put(420, 3)  # NumColors
    # cupsInteger[16] at 452: TotalPageCount, CrossFeedTransform, FeedTransform,
    # ImageBox L/T/R/B, AlternatePrimary, PrintQuality
    put(452, 1, 1, 1, 0, 0, width, height, 0x00FFFFFF, quality)
    h[1732:1796] = _cstr(media)  # PageSizeName
    return bytes(h)


def _encode_line(row: bytes) -> bytes:
    """PackBits-style encoding of one line of 24-bit pixels."""
    out = bytearray()
    literal = bytearray()

    def flush_literal() -> None:
        for i in range(0, len(literal), 128 * 3):
            chunk = literal[i : i + 128 * 3]
            n = len(chunk) // 3
            out.append(257 - n if n > 1 else 0)
            out.extend(chunk)
        literal.clear()

    for m in _RUNS.finditer(row):
        count = (m.end() - m.start()) // 3
        if count == 1:
            literal.extend(m.group(1))
            continue
        flush_literal()
        pixel = m.group(1)
        while count:
            n = min(count, 128)
            out.append(n - 1)
            out.extend(pixel)
            count -= n
    flush_literal()
    return bytes(out)


def to_pwg_raster(image: Image.Image, dpi: int, media: str, quality: int = 4) -> bytes:
    """One-page PWG raster, sRGB 8-bit, as IPP Everywhere printers expect."""
    rgb = image.convert("RGB")
    width, height = rgb.size
    raw = rgb.tobytes()
    stride = width * 3
    out = bytearray(b"RaS2")
    out += _pwg_header(width, height, dpi, media, quality)
    y = 0
    while y < height:
        row = raw[y * stride : (y + 1) * stride]
        repeat = 0
        while (repeat < 255 and y + repeat + 1 < height
               and raw[(y + repeat + 1) * stride : (y + repeat + 2) * stride] == row):
            repeat += 1
        out.append(repeat)
        out += _encode_line(row)
        y += repeat + 1
    return bytes(out)


def decode_pwg_raster(data: bytes) -> Image.Image:
    """Decode a one-page PWG raster written by ``to_pwg_raster`` (used by tests)."""
    if data[:4] != b"RaS2":
        raise ValueError("not a PWG raster")
    header = data[4 : 4 + _HEADER_SIZE]
    width, height = struct.unpack_from(">2I", header, 372)
    stride = width * 3
    pos = 4 + _HEADER_SIZE
    rows: list[bytes] = []
    while len(rows) < height:
        repeat = data[pos]
        pos += 1
        line = bytearray()
        while len(line) < stride:
            n = data[pos]
            pos += 1
            if n <= 127:
                line += data[pos : pos + 3] * (n + 1)
                pos += 3
            elif n == 128:
                line += b"\xff" * (stride - len(line))
            else:
                count = 257 - n
                line += data[pos : pos + 3 * count]
                pos += 3 * count
        rows.extend([bytes(line)] * (repeat + 1))
    return Image.frombytes("RGB", (width, height), b"".join(rows[:height]))
