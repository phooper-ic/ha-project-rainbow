"""All printable page types: the poster, a plain test page and purge pages.

This module does not import Home Assistant.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from PIL import Image

try:  # package import (inside Home Assistant) or top-level import (CLI, tests)
    from .poster import (
        A4, BLACK, BLUE, CYAN, FONT_BOLD, FONT_MEDIUM, GREEN, MAGENTA, RED, WHITE, YELLOW,
        PageSize, _Canvas, render_poster,
    )
except ImportError:  # pragma: no cover
    from poster import (  # type: ignore[no-redef]
        A4, BLACK, BLUE, CYAN, FONT_BOLD, FONT_MEDIUM, GREEN, MAGENTA, RED, WHITE, YELLOW,
        PageSize, _Canvas, render_poster,
    )

POSTER = "poster"
TEST_PAGE = "test_page"
PURGE_ALL = "purge_all"
PURGE_CYAN = "purge_cyan"
PURGE_MAGENTA = "purge_magenta"
PURGE_YELLOW = "purge_yellow"
PURGE_BLACK = "purge_black"
# What the weekly schedule and Print now can print.
WEEKLY_PAGE_TYPES = [POSTER, TEST_PAGE]
# Heavy on ink: manual maintenance only (buttons and the print action).
PURGE_PAGE_TYPES = [PURGE_ALL, PURGE_CYAN, PURGE_MAGENTA, PURGE_YELLOW, PURGE_BLACK]
PAGE_TYPES = WEEKLY_PAGE_TYPES + PURGE_PAGE_TYPES

INKS = {"cyan": CYAN, "magenta": MAGENTA, "yellow": YELLOW, "black": BLACK}
_PURGE_INK = {PURGE_CYAN: "cyan", PURGE_MAGENTA: "magenta", PURGE_YELLOW: "yellow",
              PURGE_BLACK: "black"}


@dataclass(frozen=True)
class RenderedPage:
    """A rendered page and what to call it."""

    image: Image.Image
    description: str  # the poster's message, or e.g. "Purge page: cyan"
    monochrome: bool = False  # print with print-color-mode=monochrome (black ink only)


def render_page(
    kind: str,
    day: date,
    page: PageSize = A4,
    dpi: int = 300,
    *,
    name: str | None = None,
    message: str | None = None,
    include_generated: bool = False,
    details: list[str] | None = None,
) -> RenderedPage:
    """Render any page type. ``details`` are printer/setting lines for the test page."""
    if kind == POSTER:
        image, text = render_poster(day, page, dpi, name, message, include_generated)
        return RenderedPage(image, text.message)
    if kind == TEST_PAGE:
        return RenderedPage(render_test_page(page, dpi, details or []), "Test page")
    if kind == PURGE_ALL:
        return RenderedPage(render_purge(list(INKS), page, dpi), "Purge page: all colours")
    if kind in _PURGE_INK:
        ink = _PURGE_INK[kind]
        return RenderedPage(render_purge([ink], page, dpi), f"Purge page: {ink}",
                            monochrome=ink == "black")
    raise ValueError(f"Unknown page type: {kind}")


# --- Test page -------------------------------------------------------------------


def _label(c: _Canvas, x: float, y: float, text: str, size: float = 3.2, fill=BLACK) -> None:
    c.draw.text((c.px(x), c.px(y)), text, font=c.font(FONT_MEDIUM, size), fill=fill)


def _tint(rgb: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    """``t`` of the way from white to ``rgb``."""
    return tuple(round(255 - (255 - v) * t) for v in rgb)  # type: ignore[return-value]


def render_test_page(page: PageSize, dpi: int, details: list[str]) -> Image.Image:
    """A plain diagnostic page: colour patches, tints, gradients, nozzle and line patterns."""
    c = _Canvas(page, dpi)
    w, h = page.width_mm, page.height_mm
    m = 14.0  # content margin
    inner = w - 2 * m

    # frame and corner marks show the printable area and alignment
    c.draw.rectangle([c.px(5), c.px(5), c.px(w - 5), c.px(h - 5)], outline=BLACK, width=max(1, c.px(0.2)))
    for cx, cy in ((5, 5), (w - 5, 5), (5, h - 5), (w - 5, h - 5)):
        c.draw.line([(c.px(cx - 3), c.px(cy)), (c.px(cx + 3), c.px(cy))], fill=BLACK, width=1)
        c.draw.line([(c.px(cx), c.px(cy - 3)), (c.px(cx), c.px(cy + 3))], fill=BLACK, width=1)

    c.draw.text((c.px(m), c.px(11)), "Printer test page", font=c.font(FONT_BOLD, 8), fill=BLACK)
    y = 22.0
    for line in details:
        _label(c, m, y, line, 3.0)
        y += 4.4
    y += 3

    # solid primaries and secondaries
    _label(c, m, y, "Solid colours")
    y += 5
    patches = [("C", CYAN), ("M", MAGENTA), ("Y", YELLOW), ("K", BLACK), ("R", RED), ("G", GREEN),
               ("B", BLUE)]
    pw = inner / len(patches)
    for i, (name, rgb) in enumerate(patches):
        x0 = m + i * pw
        c.draw.rectangle([c.px(x0), c.px(y), c.px(x0 + pw - 2), c.px(y + 16)], fill=rgb)
        _label(c, x0, y + 17, name, 3.0)
    y += 25

    # tints 10..100%
    _label(c, m, y, "Tints 10-100%")
    y += 5
    for name, rgb in INKS.items():
        cw = (inner - 16) / 10
        _label(c, m, y + 1, name.capitalize(), 2.8)
        for i in range(10):
            x0 = m + 16 + i * cw
            c.draw.rectangle([c.px(x0), c.px(y), c.px(x0 + cw - 0.6), c.px(y + 6)],
                             fill=_tint(rgb, (i + 1) / 10))
        y += 7.5
    y += 3

    # gradients: grey and a full hue sweep
    _label(c, m, y, "Gradients")
    y += 5
    gw, gh = c.px(inner), c.px(7)
    grey = Image.linear_gradient("L").rotate(90, expand=True).resize((gw, gh))
    c.image.paste(Image.merge("RGB", (grey, grey, grey)), (c.px(m), c.px(y)))
    y += 8.5
    hue = Image.linear_gradient("L").rotate(90, expand=True).resize((gw, gh))
    full = Image.new("L", (gw, gh), 255)
    c.image.paste(Image.merge("HSV", (hue, full, full)).convert("RGB"), (c.px(m), c.px(y + 0)))
    y += 12

    # nozzle-check style staircases, one block per ink
    _label(c, m, y, "Nozzle pattern")
    y += 5
    bw = inner / 4
    lw = max(1, round(dpi / 150))  # 2 px at 300 dpi
    for i, (name, rgb) in enumerate(INKS.items()):
        x0 = m + i * bw
        steps = 24
        seg = (bw - 4) / steps
        for row in range(3):
            for s in range(steps):
                yy = y + row * 7 + (s % 8) * 0.75
                c.draw.line([(c.px(x0 + s * seg), c.px(yy)), (c.px(x0 + (s + 1) * seg - 0.3), c.px(yy))],
                            fill=rgb, width=lw)
        _label(c, x0, y + 22, name.capitalize(), 2.8)
    y += 29

    # fine lines: 1 and 2 pixel lines and gaps, horizontal and vertical
    _label(c, m, y, "Fine lines (1 and 2 pixels)")
    y += 5
    bw = inner / 4
    bh = c.px(14)
    for i, (step, vertical) in enumerate(((1, False), (2, False), (1, True), (2, True))):
        x0, y0 = c.px(m + i * bw), c.px(y)
        x1 = x0 + c.px(bw - 3)
        if vertical:
            for x in range(x0, x1, step * 2):
                c.draw.rectangle([x, y0, x + step - 1, y0 + bh], fill=BLACK)
        else:
            for yy in range(y0, y0 + bh, step * 2):
                c.draw.rectangle([x0, yy, x1, yy + step - 1], fill=BLACK)
    y += 19

    # text sizes
    _label(c, m, y, "Text")
    y += 5
    sample = "The quick brown fox jumps over the lazy dog 0123456789"
    for pt in (6, 8, 10, 12, 16, 20):
        size_mm = pt * 25.4 / 72
        text = f"{pt} pt  {sample}"
        font = c.font(FONT_MEDIUM, size_mm)
        while c.draw.textlength(text, font=font) > c.px(inner) and " " in text:
            text = text.rsplit(" ", 1)[0]
        _label(c, m, y, text, size_mm)
        y += size_mm * 1.35
        if y > h - 20:
            break

    _label(c, m, h - 12, "Project Rainbow test page", 2.8)
    return c.image


# --- Purge pages -----------------------------------------------------------------


def render_purge(inks: list[str], page: PageSize, dpi: int) -> Image.Image:
    """Solid full-width bands, to push ink through every nozzle of the chosen inks.

    One ink: five 36 mm bands of that ink only (labels included), about 60% coverage.
    All inks: one 50 mm band per ink, about 18% coverage each.
    """
    c = _Canvas(page, dpi)
    w, h = page.width_mm, page.height_mm
    m = 10.0
    single = len(inks) == 1
    title_colour = INKS[inks[0]] if single else BLACK
    title = f"Purge page: {inks[0]}" if single else "Purge page: cyan, magenta, yellow, black"
    c.draw.text((c.px(m), c.px(9)), title, font=c.font(FONT_BOLD, 5.5), fill=title_colour)

    bands = [inks[0]] * 5 if single else inks
    band_h = 36.0 if single else 50.0
    gap = (h - 24 - 14 - band_h * len(bands)) / max(1, len(bands) - 1)
    y = 22.0
    font = c.font(FONT_BOLD, 7)
    for ink in bands:
        c.draw.rectangle([c.px(m), c.px(y), c.px(w - m), c.px(y + band_h)], fill=INKS[ink])
        if not single:  # white (no ink) label inside the band
            c.draw.text((c.px(m + 4), c.px(y + 3)), ink.capitalize(), font=font, fill=WHITE)
        y += band_h + gap
    c.draw.text((c.px(m), c.px(h - 11)), "Project Rainbow purge page", font=c.font(FONT_MEDIUM, 2.8),
                fill=title_colour)
    return c.image
