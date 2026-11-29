import io
import struct

from PIL import Image, ImageChops, ImageDraw

import encoders


def _sample() -> Image.Image:
    image = Image.new("RGB", (301, 97), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle([10, 10, 200, 40], fill=(0, 255, 255))
    draw.ellipse([150, 20, 290, 90], fill=(255, 0, 255))
    for x in range(0, 301, 3):  # single-pixel detail forces literal runs
        image.putpixel((x, 60), (x % 256, 0, 255 - x % 256))
    return image


def test_pwg_round_trip_is_lossless():
    image = _sample()
    data = encoders.to_pwg_raster(image, 300, "iso_a4_210x297mm", 4)
    assert data[:4] == b"RaS2"
    back = encoders.decode_pwg_raster(data)
    assert ImageChops.difference(image, back).getbbox() is None


def test_pwg_header_fields():
    data = encoders.to_pwg_raster(_sample(), 300, "iso_a4_210x297mm", 5)
    header = data[4:4 + 1796]
    assert header[:9] == b"PwgRaster"
    assert struct.unpack_from(">2I", header, 276) == (300, 300)
    assert struct.unpack_from(">2I", header, 372) == (301, 97)
    assert struct.unpack_from(">I", header, 400)[0] == 19  # sRGB
    assert struct.unpack_from(">I", header, 452 + 8 * 4)[0] == 5  # PrintQuality
    assert header[1732:1748] == b"iso_a4_210x297mm"


def test_long_runs_and_tall_repeats():
    image = Image.new("RGB", (700, 600), (255, 255, 0))  # >128 px runs, >256 repeated lines
    back = encoders.decode_pwg_raster(encoders.to_pwg_raster(image, 300, "x"))
    assert ImageChops.difference(image, back).getbbox() is None


def test_jpeg_and_pdf():
    image = _sample()
    jpeg = encoders.to_jpeg(image, 300)
    decoded = Image.open(io.BytesIO(jpeg))
    assert decoded.format == "JPEG" and decoded.size == image.size
    assert decoded.info.get("dpi") == (300, 300)
    assert encoders.to_pdf(image, 300).startswith(b"%PDF")


def test_choose_format():
    hp = ["application/vnd.hp-PCL", "image/jpeg", "image/urf", "image/pwg-raster"]
    assert encoders.choose_format(hp) == "image/jpeg"
    assert encoders.choose_format(hp, override="image/pwg-raster") == "image/pwg-raster"
    assert encoders.choose_format(hp, override="application/pdf") == "image/jpeg"
    assert encoders.choose_format(["image/urf", "application/pdf"]) == "application/pdf"
    assert encoders.choose_format(["image/urf"]) is None
