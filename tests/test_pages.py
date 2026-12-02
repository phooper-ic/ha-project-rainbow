from datetime import date

import pytest

import pages
import poster

DAY = date(2026, 12, 7)


@pytest.mark.parametrize("kind", pages.PAGE_TYPES)
@pytest.mark.parametrize("page", [poster.A4, poster.LETTER])
def test_every_page_type_renders(kind, page):
    rendered = pages.render_page(kind, DAY, page, 100, details=["Printer: Example"])
    assert rendered.image.size == (round(page.width_mm * 100 / 25.4), round(page.height_mm * 100 / 25.4))
    assert rendered.description
    assert rendered.monochrome == (kind == pages.PURGE_BLACK)


@pytest.mark.parametrize("kind,ink", [
    (pages.PURGE_CYAN, "cyan"), (pages.PURGE_MAGENTA, "magenta"),
    (pages.PURGE_YELLOW, "yellow"), (pages.PURGE_BLACK, "black"),
])
def test_single_ink_purge_uses_only_that_ink(kind, ink):
    stats = poster.coverage_stats(pages.render_page(kind, DAY, dpi=100).image)
    assert stats[ink] > 0.4
    assert all(v < 0.005 for k, v in stats.items() if k != ink)


def test_purge_all_covers_every_ink():
    stats = poster.coverage_stats(pages.render_page(pages.PURGE_ALL, DAY, dpi=100).image)
    assert all(0.1 < v < 0.25 for v in stats.values())


def test_test_page_is_modest_and_uses_every_ink():
    stats = poster.coverage_stats(pages.render_page(pages.TEST_PAGE, DAY, dpi=100).image)
    assert all(0.01 < v < 0.1 for v in stats.values())


def test_poster_passes_message_through():
    rendered = pages.render_page(pages.POSTER, DAY, dpi=72, message="Hello rainbow")
    assert rendered.description == "Hello rainbow"


def test_unknown_page_type():
    with pytest.raises(ValueError):
        pages.render_page("glitter", DAY)
