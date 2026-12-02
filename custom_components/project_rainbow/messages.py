"""Weekly message selection: curated messages plus a procedural generator.

The choice depends only on the week (the Monday of the given date), so a
reprint in the same week produces the same poster. Weeks alternate between
curated and procedural messages; curated ones are walked through in a fixed
shuffled order, so none repeats until the whole list has been used.

This module does not import Home Assistant.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

MESSAGES_FILE = Path(__file__).with_name("messages.txt")
_SEED = "project-rainbow"


@dataclass(frozen=True)
class WeeklyText:
    """All the words on one poster."""

    message: str
    forecast: str
    week_start: date


def week_start(day: date) -> date:
    """Monday of the week containing ``day``."""
    return day - timedelta(days=day.weekday())


def week_number(day: date) -> int:
    """Absolute week count since 0001-01-01 (a Monday)."""
    return (week_start(day).toordinal() - 1) // 7


def load_curated(path: Path = MESSAGES_FILE) -> list[str]:
    """Curated messages, ignoring blank lines and # comments."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]


# --- Procedural generator ------------------------------------------------------

_FRAGMENTS: dict[str, list[str]] = {
    "verb": [
        "synergise", "supercharge", "jazz up", "turbocharge", "sprinkle glitter on",
        "high-five", "moonwalk through", "optimise", "befriend", "celebrate",
    ],
    "thing": [  # plural nouns
        "spreadsheets", "sandwiches", "emails", "socks", "breakfasts", "meetings",
        "to-do lists", "houseplants", "biscuits", "shoelaces", "teaspoons",
    ],
    "adverb": [
        "spectacularly", "magnificently", "fabulously", "outrageously",
        "joyfully", "unstoppably", "sparklingly", "heroically",
    ],
    "adj": [
        "fabulous", "unstoppable", "dazzling", "magnificent", "radiant",
        "legendary", "splendid", "marvellous", "sparkly", "terrific",
    ],
    "group": [
        "unicorns", "experts", "rainbows", "lollipops", "biscuits",
        "houseplants", "printers", "squirrels", "clouds", "teaspoons",
    ],
    "colour": ["cyan", "magenta", "yellow", "black", "rainbow"],
    "printerish": [
        "the cyan channel", "the paper tray", "the magenta nozzles",
        "the print head", "the yellow ink", "the paper feed", "the black cartridge",
    ],
    "treat": ["lollipop", "cupcake", "rainbow", "sprinkle", "jelly bean", "marshmallow"],
}

_TEMPLATES = [
    "This week you will {verb} your {thing} {adverb}.",
    "{pct}% of {group} agree: you are {adj}.",
    "Leverage your inner {treat} to {verb} your {thing}!",
    "Stay {adj}. Stay {adj2}. Stay {colour}.",
    "Breaking news: you are {adj}. More at eleven.",
    "Today's key performance indicator: being {adj}.",
    "Be the {treat} in a world full of {thing}.",
    "Official memo: you are now Head of Being {Adj}.",
    "All your {thing} are opportunities to be {adj}. Even {printerish} agrees.",
    "Remember to {verb} your {thing}. And {printerish}, while you're there.",
    "You are {adj} in at least {n} colours.",
    "Warning: this week may contain traces of being {adj}.",
]

_FORECASTS = [
    "Today's forecast: 100% chance of rainbows.",
    "Outlook: sunny, with scattered sprinkles.",
    "Forecast: light lollipop showers, clearing to awesome.",
    "Weather warning: severe outbreaks of cheerfulness.",
    "Pollen count: low. Fabulousness count: very high.",
    "Visibility: excellent. Especially of your potential.",
    "Wind: gentle breeze of good vibes from the south-west.",
    "Tide times: high spirits all day.",
]


def procedural_message(rng: random.Random) -> str:
    """One generated message."""
    template = rng.choice(_TEMPLATES)
    picks = {key: rng.choice(values) for key, values in _FRAGMENTS.items()}
    picks["adj2"] = rng.choice([a for a in _FRAGMENTS["adj"] if a != picks["adj"]])
    picks["Adj"] = picks["adj"].capitalize()
    picks["pct"] = rng.choice([97, 98, 99, 100, 110, 150])
    picks["n"] = rng.choice(["four", "seven", "eleven", "all of the"])
    return template.format(**picks)


def weekly_text(day: date, curated: list[str] | None = None,
                include_generated: bool = False) -> WeeklyText:
    """The message and forecast for the week containing ``day``.

    Curated only (the default): walk the curated list in a fixed shuffled
    order, one per week. With ``include_generated``, alternate weeks use a
    procedurally generated message instead.
    """
    curated = load_curated() if curated is None else curated
    week = week_number(day)
    rng = random.Random(f"{_SEED}-{week}")
    forecast = rng.choice(_FORECASTS)

    order = list(range(len(curated)))
    random.Random(_SEED).shuffle(order)
    if not curated or (include_generated and week % 2 == 1):
        message = procedural_message(rng)
    else:
        step = week // 2 if include_generated else week
        message = curated[order[step % len(curated)]]
    return WeeklyText(message=message, forecast=forecast, week_start=week_start(day))
