from datetime import date

import pytest

import poster


@pytest.mark.parametrize("page", [poster.A4, poster.LETTER])
def test_render_size_and_coverage(page):
    image, text = poster.render_poster(date(2026, 11, 30), page=page, dpi=150)
    assert image.size == (round(page.width_mm * 150 / 25.4), round(page.height_mm * 150 / 25.4))
    stats = poster.coverage_stats(image)
    # Every channel gets used, but ink stays modest.
    for channel, value in stats.items():
        assert 0.02 < value < 0.12, (channel, value)
    assert text.message


def test_message_override_and_name():
    _, text = poster.render_poster(date(2026, 11, 30), dpi=100, name="Testers",
                                   message="Custom message")
    assert text.message == "Custom message"


def test_render_is_deterministic():
    a, _ = poster.render_poster(date(2026, 11, 30), dpi=100)
    b, _ = poster.render_poster(date(2026, 12, 2), dpi=100)
    assert a.tobytes() == b.tobytes()


def test_solid_primaries_present():
    image, _ = poster.render_poster(date(2026, 11, 30), dpi=100)
    colours = {rgb for _, rgb in image.getcolors(maxcolors=1 << 20)}
    for rgb in (poster.CYAN, poster.MAGENTA, poster.YELLOW, poster.BLACK):
        assert rgb in colours


@pytest.mark.parametrize("media,expected", [
    ("iso_a4_210x297mm", poster.A4),
    ("na_letter_8.5x11in", poster.LETTER),
    (None, poster.A4),
])
def test_page_for_media(media, expected):
    assert poster.page_for_media(media) is expected
