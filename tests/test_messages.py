from datetime import date, timedelta

import messages


def test_curated_file_loads_without_comments():
    curated = messages.load_curated()
    assert len(curated) >= 50
    assert not any(line.startswith("#") for line in curated)
    assert "Everything is rainbows and lollipops!" in curated


def test_same_week_same_text():
    monday = date(2026, 11, 30)
    sunday = monday + timedelta(days=6)
    assert messages.weekly_text(monday) == messages.weekly_text(sunday)
    assert messages.weekly_text(monday).week_start == monday


def test_next_week_differs():
    a = messages.weekly_text(date(2026, 11, 30))
    b = messages.weekly_text(date(2026, 12, 7))
    assert a.message != b.message


def test_curated_only_by_default_and_no_repeats_until_exhausted():
    curated = messages.load_curated()
    start = date(2026, 1, 5)
    seen = [messages.weekly_text(start + timedelta(weeks=i)).message for i in range(len(curated))]
    assert all(m in curated for m in seen)
    assert len(set(seen)) == len(curated)


def test_mixed_alternates_curated_and_generated():
    curated = messages.load_curated()
    start = date(2026, 1, 5)
    seen = [messages.weekly_text(start + timedelta(weeks=i), include_generated=True).message
            for i in range(2 * len(curated))]
    curated_weeks = [m for m in seen if m in curated]
    assert len(curated_weeks) == len(set(curated_weeks)) == len(curated)
    assert len(seen) - len(curated_weeks) == len(curated)


def test_procedural_messages_are_filled_in():
    import random

    for seed in range(200):
        text = messages.procedural_message(random.Random(seed))
        assert "{" not in text and "}" not in text
        assert text[0].isupper() or text[0].isdigit()
