"""Render the weekly Project Rainbow poster with Pillow.

The design deliberately includes solid areas of the printer's primaries:
the rainbow bands are pure sRGB red, yellow, green, cyan, blue and magenta
(each a single ink or a pair of inks after the printer's colour
conversion), and the text and lollipop sticks are pure black.

This module does not import Home Assistant. To preview without HA, use
scripts/rainbow.py from the repository root.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

try:  # package import (inside Home Assistant) or script import (CLI, tests)
    from .messages import WeeklyText, weekly_text
except ImportError:  # pragma: no cover
    from messages import WeeklyText, weekly_text  # type: ignore[no-redef]

FONT_DIR = Path(__file__).with_name("fonts")
FONT_BOLD = FONT_DIR / "Fredoka-Bold.ttf"
FONT_MEDIUM = FONT_DIR / "Fredoka-Medium.ttf"

# Pure sRGB colours; printers map these to (near) solid single or paired inks.
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
RED = (255, 0, 0)  # magenta + yellow
YELLOW = (255, 255, 0)  # yellow
GREEN = (0, 255, 0)  # cyan + yellow
CYAN = (0, 255, 255)  # cyan
BLUE = (0, 0, 255)  # cyan + magenta
MAGENTA = (255, 0, 255)  # magenta
RAINBOW = [RED, YELLOW, GREEN, CYAN, BLUE, MAGENTA]


@dataclass(frozen=True)
class PageSize:
    """Paper size in millimetres."""

    name: str
    width_mm: float
    height_mm: float


A4 = PageSize("iso_a4_210x297mm", 210.0, 297.0)
LETTER = PageSize("na_letter_8.5x11in", 215.9, 279.4)
PAGES = {"a4": A4, "letter": LETTER}


def page_for_media(media: str | None) -> PageSize:
    """Pick the layout for an IPP media keyword (A4 unless it is a US size)."""
    if media and media.startswith("na_"):
        return LETTER
    return A4


class _Canvas:
    """Drawing helpers in millimetres."""

    def __init__(self, page: PageSize, dpi: int) -> None:
        self.page = page
        self.scale = dpi / 25.4
        self.width = round(page.width_mm * self.scale)
        self.height = round(page.height_mm * self.scale)
        self.image = Image.new("RGB", (self.width, self.height), WHITE)
        self.draw = ImageDraw.Draw(self.image)

    def px(self, mm: float) -> int:
        return round(mm * self.scale)

    def font(self, path: Path, size_mm: float) -> ImageFont.ImageFont:
        size = max(1, self.px(size_mm))
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:  # pragma: no cover - font missing from the install
            try:
                return ImageFont.load_default(size=size)  # Pillow >= 10.1
            except TypeError:
                return ImageFont.load_default()


def _box_overlaps(box: tuple[int, int, int, int], boxes: list[tuple[int, int, int, int]]) -> bool:
    x0, y0, x1, y1 = box
    return any(x0 < b[2] and x1 > b[0] and y0 < b[3] and y1 > b[1] for b in boxes)


def _draw_greeting(c: _Canvas, text: str, top_mm: float, keepout: list) -> None:
    """Greeting with each letter in a rainbow colour, outlined in black."""
    size = 17.0
    while True:
        font = c.font(FONT_BOLD, size)
        if c.draw.textlength(text, font=font) <= c.px(c.page.width_mm - 30) or size < 8:
            break
        size -= 0.5
    stroke = c.px(0.7)
    total = c.draw.textlength(text, font=font)
    x = (c.width - total) / 2
    y = c.px(top_mm)
    colours = [MAGENTA, BLUE, CYAN, GREEN, YELLOW, RED]
    i = 0
    for ch in text:
        if not ch.isspace():
            c.draw.text((x, y), ch, font=font, fill=colours[i % len(colours)],
                        stroke_width=stroke, stroke_fill=BLACK)
            i += 1
        x += c.draw.textlength(ch, font=font)
    bbox = c.draw.textbbox(((c.width - total) / 2, y), text, font=font, stroke_width=stroke)
    keepout.append(bbox)


def _draw_cloud(c: _Canvas, cx: float, base_y: float, size: float) -> tuple[int, int, int, int]:
    """A puffy white cloud with a black outline; returns its bounding box (px)."""
    puffs = [(-0.55, -0.25, 0.38), (-0.15, -0.5, 0.5), (0.35, -0.38, 0.42), (0.7, -0.15, 0.3),
             (-0.85, -0.1, 0.27)]
    outline = 0.9
    for fill, grow in ((BLACK, outline), (WHITE, 0.0)):
        for dx, dy, r in puffs:
            rr = r * size + grow
            x, y = cx + dx * size, base_y + dy * size
            c.draw.ellipse([c.px(x - rr), c.px(y - rr), c.px(x + rr), c.px(y + rr)], fill=fill)
        # flat-ish bottom
        c.draw.rounded_rectangle(
            [c.px(cx - 1.1 * size - grow), c.px(base_y - 0.3 * size - grow),
             c.px(cx + 1.0 * size + grow), c.px(base_y + 0.12 * size + grow)],
            radius=c.px(0.12 * size + grow), fill=fill)
    return (c.px(cx - 1.25 * size), c.px(base_y - 1.1 * size),
            c.px(cx + 1.15 * size), c.px(base_y + 0.25 * size))


def _draw_rainbow(c: _Canvas, cy_mm: float, r_outer: float, band: float, keepout: list) -> None:
    cx = c.page.width_mm / 2
    for i, colour in enumerate(RAINBOW):
        r = r_outer - i * band
        c.draw.pieslice([c.px(cx - r), c.px(cy_mm - r), c.px(cx + r), c.px(cy_mm + r)],
                        180, 360, fill=colour)
    r_in = r_outer - len(RAINBOW) * band
    c.draw.pieslice([c.px(cx - r_in), c.px(cy_mm - r_in), c.px(cx + r_in), c.px(cy_mm + r_in)],
                    180, 360, fill=WHITE)
    keepout.append((c.px(cx - r_outer), c.px(cy_mm - r_outer), c.px(cx + r_outer), c.px(cy_mm)))
    foot = (r_outer + r_in) / 2
    for side in (-1, 1):
        keepout.append(_draw_cloud(c, cx + side * foot, cy_mm + 4, 13))


def _draw_sun(c: _Canvas, cx: float, cy: float, r: float, keepout: list) -> None:
    """A smiling yellow sun with short rays."""
    line = c.px(0.8)
    for i in range(12):
        a = i * math.pi / 6
        x0, y0 = cx + (r + 2.5) * math.cos(a), cy + (r + 2.5) * math.sin(a)
        x1, y1 = cx + (r + 7) * math.cos(a), cy + (r + 7) * math.sin(a)
        c.draw.line([(c.px(x0), c.px(y0)), (c.px(x1), c.px(y1))], fill=YELLOW, width=c.px(2.2))
    c.draw.ellipse([c.px(cx - r), c.px(cy - r), c.px(cx + r), c.px(cy + r)],
                   fill=YELLOW, outline=BLACK, width=line)
    for side in (-1, 1):  # eyes and rosy cheeks
        ex = cx + side * r * 0.35
        c.draw.ellipse([c.px(ex - 1.3), c.px(cy - r * 0.3 - 1.8), c.px(ex + 1.3), c.px(cy - r * 0.3 + 1.8)],
                       fill=BLACK)
        chx = cx + side * r * 0.58
        c.draw.ellipse([c.px(chx - 2.2), c.px(cy + r * 0.12 - 1.4), c.px(chx + 2.2),
                        c.px(cy + r * 0.12 + 1.4)], fill=MAGENTA)
    c.draw.arc([c.px(cx - r * 0.5), c.px(cy - r * 0.35), c.px(cx + r * 0.5), c.px(cy + r * 0.55)],
               20, 160, fill=BLACK, width=c.px(1.2))
    reach = r + 8
    keepout.append((c.px(cx - reach), c.px(cy - reach), c.px(cx + reach), c.px(cy + reach)))


def _wrap(c: _Canvas, text: str, font, max_width: int) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and c.draw.textlength(trial, font=font) > max_width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


def _draw_message(c: _Canvas, text: str, top_mm: float, bottom_mm: float, keepout: list) -> None:
    """The message in black, as large as fits between top and bottom."""
    max_width = c.px(c.page.width_mm - 36)
    box_h = c.px(bottom_mm - top_mm)
    size = 16.0
    while True:
        font = c.font(FONT_BOLD, size)
        lines = _wrap(c, text, font, max_width)
        line_h = c.px(size * 1.12)
        if len(lines) * line_h <= box_h or size <= 7:
            break
        size -= 0.5
    y = c.px(top_mm) + (box_h - len(lines) * line_h) // 2
    for line in lines:
        w = c.draw.textlength(line, font=font)
        x = (c.width - w) / 2
        c.draw.text((x, y), line, font=font, fill=BLACK)
        keepout.append(c.draw.textbbox((x, y), line, font=font))
        y += line_h


def _draw_lollipop(c: _Canvas, cx: float, cy: float, r: float, stick_bottom: float,
                   colour: tuple[int, int, int], bow: tuple[int, int, int]) -> tuple:
    # stick
    c.draw.rounded_rectangle([c.px(cx - 1.4), c.px(cy), c.px(cx + 1.4), c.px(stick_bottom)],
                             radius=c.px(1.4), fill=BLACK)
    # candy: outline, colour disc, white spiral
    c.draw.ellipse([c.px(cx - r - 0.9), c.px(cy - r - 0.9), c.px(cx + r + 0.9), c.px(cy + r + 0.9)],
                   fill=BLACK)
    c.draw.ellipse([c.px(cx - r), c.px(cy - r), c.px(cx + r), c.px(cy + r)], fill=colour)
    turns = 3.0
    points = []
    steps = 240
    for i in range(steps + 1):
        t = i / steps
        theta = t * turns * 2 * math.pi
        rad = t * (r - 2.0)
        points.append((c.px(cx + rad * math.cos(theta)), c.px(cy + rad * math.sin(theta))))
    c.draw.line(points, fill=WHITE, width=c.px(2.2), joint="curve")
    # bow just below the candy
    by = cy + r + 4
    for side in (-1, 1):
        c.draw.polygon([(c.px(cx), c.px(by)), (c.px(cx + side * 6), c.px(by - 3.5)),
                        (c.px(cx + side * 6), c.px(by + 3.5))], fill=bow, outline=BLACK,
                       width=c.px(0.5))
    c.draw.ellipse([c.px(cx - 1.8), c.px(by - 1.8), c.px(cx + 1.8), c.px(by + 1.8)], fill=bow,
                   outline=BLACK, width=c.px(0.5))
    return (c.px(cx - r - 2), c.px(cy - r - 2), c.px(cx + r + 2), c.px(stick_bottom))


def _draw_star(c: _Canvas, cx: float, cy: float, r: float, angle: float, colour) -> None:
    pts = []
    for i in range(10):
        rad = r if i % 2 == 0 else r * 0.45
        a = angle + i * math.pi / 5 - math.pi / 2
        pts.append((c.px(cx + rad * math.cos(a)), c.px(cy + rad * math.sin(a))))
    c.draw.polygon(pts, fill=colour, outline=BLACK, width=max(1, c.px(0.35)))


def _draw_sprinkle(c: _Canvas, cx: float, cy: float, angle: float, colour) -> None:
    length, width = 4.2, 1.3
    dx, dy = math.cos(angle), math.sin(angle)
    hx, hy = dx * length / 2, dy * length / 2
    wx, wy = -dy * width / 2, dx * width / 2
    pts = [(cx + hx + wx, cy + hy + wy), (cx + hx - wx, cy + hy - wy),
           (cx - hx - wx, cy - hy - wy), (cx - hx + wx, cy - hy + wy)]
    c.draw.polygon([(c.px(x), c.px(y)) for x, y in pts], fill=colour)


def _scatter(c: _Canvas, rng: random.Random, keepout: list, count: int, margin: float,
             radius: float, draw_one) -> None:
    """Place decorations at random spots that avoid everything already drawn."""
    placed = 0
    for _ in range(count * 40):
        if placed >= count:
            break
        x = rng.uniform(margin, c.page.width_mm - margin)
        y = rng.uniform(margin, c.page.height_mm - margin)
        box = (c.px(x - radius - 2), c.px(y - radius - 2), c.px(x + radius + 2), c.px(y + radius + 2))
        if _box_overlaps(box, keepout):
            continue
        draw_one(x, y)
        keepout.append(box)
        placed += 1


def render_poster(
    day: date,
    page: PageSize = A4,
    dpi: int = 300,
    name: str | None = None,
    message: str | None = None,
    include_generated: bool = False,
) -> tuple[Image.Image, WeeklyText]:
    """Render the poster for the week containing ``day``."""
    text = weekly_text(day, include_generated=include_generated)
    if message:
        text = WeeklyText(message=message, forecast=text.forecast, week_start=text.week_start)
    rng = random.Random(f"project-rainbow-art-{text.week_start.isoformat()}")
    c = _Canvas(page, dpi)
    keepout: list[tuple[int, int, int, int]] = []
    w, h = page.width_mm, page.height_mm

    greeting = f"Happy Monday, {name.strip()}!" if name and name.strip() else "Happy Monday!"
    _draw_greeting(c, greeting, 11, keepout)

    rainbow_cy = 112.0
    _draw_rainbow(c, rainbow_cy, r_outer=70, band=4.5, keepout=keepout)

    _draw_sun(c, w / 2, rainbow_cy - 19, 13, keepout)

    # forecast, under the rainbow
    font = c.font(FONT_MEDIUM, 5.6)
    fw = c.draw.textlength(text.forecast, font=font)
    fy = c.px(rainbow_cy + 9)
    c.draw.text(((c.width - fw) / 2, fy), text.forecast, font=font, fill=BLUE)
    keepout.append(c.draw.textbbox(((c.width - fw) / 2, fy), text.forecast, font=font))

    # lollipops along the bottom
    stick_bottom = h - 18
    colours = [MAGENTA, CYAN, YELLOW, RED, BLUE, GREEN]
    rng.shuffle(colours)
    count = 5
    for i in range(count):
        cx = 26 + (w - 52) * i / (count - 1)
        cy = h - 62 + rng.uniform(-6, 6)
        bow = colours[(i + 3) % len(colours)]
        keepout.append(_draw_lollipop(c, cx, cy, 13, stick_bottom, colours[i], bow))

    message_top = rainbow_cy + 22
    message_bottom = h - 62 - 13 - 10
    _draw_message(c, text.message, message_top, message_bottom, keepout)

    # footer
    font = c.font(FONT_MEDIUM, 3.3)
    footer = (f"Week of {text.week_start.day} {text.week_start:%B %Y}  ·  "
              "Project Rainbow: keeping spirits high and nozzles clear")
    fw = c.draw.textlength(footer, font=font)
    fy = c.px(h - 13)
    c.draw.text(((c.width - fw) / 2, fy), footer, font=font, fill=BLACK)
    keepout.append(c.draw.textbbox(((c.width - fw) / 2, fy), footer, font=font))

    # stars and sprinkles in the gaps
    _scatter(c, rng, keepout, 9, 12, 4.5,
             lambda x, y: _draw_star(c, x, y, rng.uniform(3.0, 4.5), rng.uniform(0, 1.2),
                                     rng.choice([YELLOW, CYAN, MAGENTA, YELLOW])))
    _scatter(c, rng, keepout, 45, 9, 2.2,
             lambda x, y: _draw_sprinkle(c, x, y, rng.uniform(0, math.pi), rng.choice(RAINBOW)))

    return c.image, text


def coverage_stats(image: Image.Image) -> dict[str, float]:
    """Approximate ink coverage per channel (0-1), using simple full-GCR CMYK.

    The printer's own colour management will differ; this is for comparing
    designs and keeping ink use modest, not an exact prediction.
    """
    r, g, b = image.convert("RGB").split()
    c, m, y = (ImageChops.invert(ch) for ch in (r, g, b))
    k = ImageChops.darker(ImageChops.darker(c, m), y)
    channels = {
        "cyan": ImageChops.subtract(c, k),
        "magenta": ImageChops.subtract(m, k),
        "yellow": ImageChops.subtract(y, k),
        "black": k,
    }
    return {name: ImageStat.Stat(ch).mean[0] / 255 for name, ch in channels.items()}
