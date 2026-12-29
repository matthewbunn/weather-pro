"""The week ahead for each vehicle, and tips that fit the weather that comes.

Nothing here knows Home Assistant. Tires losing 1 psi for each 10°F, and batteries losing
a third of their strength at 32°F and more than half at 0°F, come from AAA. When a tip is
worth showing was picked.
"""

from datetime import date, datetime
from itertools import groupby
import math
from typing import Any
from zoneinfo import ZoneInfo

from .commute import icy_glass
from .driving import CARE, GOOD, MOTORCYCLE, NO, Hour, reasons, road

SLIPPERY = ("snow", "ice", "glaze")
FIRST, LAST = 7, 20  # the hours of a day that count for the week
SURE_DAYS = 3
MOST_TIPS = 4


def _hour_words(hour: int) -> str:
    return f"{hour % 12 or 12} {'AM' if hour % 24 < 12 else 'PM'}"


class Times:
    """Puts times into words, by the clock of the place."""

    def __init__(self, tz: str, now: float) -> None:
        """Remember the place and today."""
        self.zone = ZoneInfo(tz)
        self.today = self.of(now).date()

    def of(self, at: float) -> datetime:
        """Return the local time."""
        return datetime.fromtimestamp(at, self.zone)

    def day(self, day: date) -> str:
        """Return the name of a day."""
        return {0: "today", 1: "tomorrow"}.get((day - self.today).days, f"{day:%A}")

    def when(self, at: float) -> str:
        """Return the hour, with the day when that is not today."""
        local = self.of(at)
        words = _hour_words(local.hour)
        return words if local.date() == self.today else f"{self.day(local.date())} {words}"


def _good_run(hours: list[Hour], levels: list[int]) -> tuple[Hour, Hour] | None:
    """Return the first and the last hour of the longest good time."""
    best: list[Hour] = []
    for good, run in groupby(zip(hours, levels, strict=True), key=lambda p: p[1] == GOOD):
        found = [h for h, _ in run]
        if good and len(found) > len(best):
            best = found
    return (best[0], best[-1]) if len(best) >= 3 else None


def _day(
    kind: str, hours: list[Hour], alerts: list[dict[str, Any]], times: Times
) -> dict[str, Any]:
    """Return how one day looks for one kind of vehicle."""
    lists = [reasons(kind, h, alerts) for h in hours]
    levels = [found[0].level if found else GOOD for found in lists]
    level = CARE
    if levels.count(GOOD) >= 0.75 * len(levels):
        level = GOOD
    elif levels.count(NO) > 0.5 * len(levels):
        level = NO
    words = "Good most of the day" if any(levels) else "Good all day"
    if level:
        tops = [found[0].words for found in lists if found and found[0].level >= level]
        words = max(tops, key=tops.count) if tops else "Changing through the day"
        if run := _good_run(hours, levels):
            start, stop = (times.of(h.time).hour for h in run)
            words += f". Good {_hour_words(start)} to {_hour_words(stop + 1)}"
    return {"level": level, "words": words}


def week(
    hours: list[Hour],
    alerts: list[dict[str, Any]],
    vehicles: list[dict[str, Any]],
    times: Times,
) -> dict[str, Any] | None:
    """Return a level for each day and vehicle, and the best day to ride."""
    # An alert without an end is not for the whole week.
    alerts = [a for a in alerts if a.get("ends")]
    days = [
        (day, [h for h in run if FIRST <= times.of(h.time).hour <= LAST])
        for day, run in groupby(hours, key=lambda h: times.of(h.time).date())
    ]
    days = [(day, run) for day, run in days if len(run) >= 3]
    if not vehicles or not days:
        return None
    bikes = any(v["kind"] == MOTORCYCLE for v in vehicles)
    best = None
    if bikes:
        # Dry and calm all day, and then the closest to 72°F.
        fits = []
        for day, run in days:
            light = [h for h in run if h.day]
            if len(light) >= 3 and _day(MOTORCYCLE, light, alerts, times)["level"] == GOOD:
                fits.append((abs(max(h.feels for h in light) - 22), day))
        if fits:
            best = times.day(min(fits)[1])
        best = f"Best day to ride: {best}" if best else "No really good day to ride in sight"
    return {
        "best": best,
        "days": [
            {"name": f"{day:%a}", "sure": (day - times.today).days <= SURE_DAYS}
            for day, _ in days
        ],
        "vehicles": [
            {
                "id": v.get("id"),
                "name": v["name"],
                "kind": v["kind"],
                "days": [_day(v["kind"], run, alerts, times) for _, run in days],
            }
            for v in vehicles
        ],
    }


def tips(
    hours: list[Hour],
    past: list[float],
    vehicles: list[dict[str, Any]],
    metric: bool,
    times: Times,
) -> list[dict[str, str]]:
    """Return what to do about the weather that comes, the most urgent first.

    `past` are the temperatures of the last day in °C.
    """
    found: list[dict[str, str]] = []
    bikes = any(v["kind"] == MOTORCYCLE for v in vehicles)
    cars = not vehicles or any(v["kind"] != MOTORCYCLE for v in vehicles)
    soon, days2, days3 = hours[:24], hours[:48], hours[:72]

    def add(icon: str, title: str, text: str) -> None:
        found.append({"icon": icon, "title": title, "text": text})

    def warmth(celsius: float) -> str:
        return f"{round(celsius if metric else celsius * 1.8 + 32)}°"

    pour = next((h for h in soon if h.rain >= 8), None)
    if pour:
        add(
            "weather-pouring",
            f"Heavy rain around {times.when(pour.time)}",
            "Stay off low roads that flood, and never drive through water you can’t judge.",
        )
    blow = max(soon, key=lambda h: h.gust)
    if blow.gust >= 45:
        add(
            "weather-windy",
            "Park away from trees",
            f"{blow.gust_words} around {times.when(blow.time)}.",
        )
    # The night that comes: the car stands until morning.
    glass = next((h for h in soon if icy_glass(h) and 3 <= times.of(h.time).hour <= 9), None)
    if cars and glass:
        add(
            "car-defrost-front",
            f"Ice on the windshield {times.day(times.of(glass.time).date())} morning",
            "Cover the glass tonight, or plan 5 minutes to scrape. Hot water can crack it.",
        )
    coldest = min(days3, key=lambda h: h.air)
    if coldest.air <= -7:
        add(
            "car-battery",
            f"Down to {warmth(coldest.air)} {times.when(coldest.time)}",
            "A battery loses a third of its strength at freezing and more than half at"
            f" {'-18°' if metric else '0°'}. If it starts slowly now, have it tested.",
        )
    drop = (sum(past) / len(past) - coldest.air) * 1.8 if past else 0
    if drop >= 20:
        psi = math.floor(drop / 10)
        add(
            "car-tire-alert",
            f"Tires will lose about {round(psi * 0.07, 1)} bar"
            if metric
            else f"Tires will lose about {psi} psi",
            f"It drops to {warmth(coldest.air)} by {times.when(coldest.time)}."
            " Check them cold, before you drive.",
        )
    rain = next((h for h in soon if h.falling), None)
    if bikes and rain and not hours[0].falling:
        add(
            "motorbike",
            f"Cover the bike before {times.when(rain.time)}",
            "Rain is coming. Put the cover on dry, so it doesn’t trap water.",
        )
    slick = next((h for h in days2 if h.road in SLIPPERY), None)
    if cars and slick:
        add(
            "wiper-wash",
            "Fill up on winter washer fluid",
            "Salt and slush blind a windshield fast, and plain water freezes on it.",
        )
        add(
            "car-wash",
            "Rinse underneath afterwards",
            "Road salt keeps eating at the metal. AAA advises a wash every week in winter.",
        )
    hot = max(soon, key=lambda h: h.air)
    if cars and hot.air >= 27:
        add(
            "thermometer-high",
            "A parked car gets dangerously hot",
            f"{warmth(hot.air)} around {times.when(hot.time)}. Leave no child or pet"
            " inside, not even for a minute.",
        )
    if not slick:
        _wash(hours, days2, times, add)
    return found[:MOST_TIPS]


def _wash(hours: list[Hour], days2: list[Hour], times: Times, add) -> None:
    """Tell if it is worth washing."""
    wet = next((h for h in hours if h.falling), None)
    if wet is None or wet not in days2:
        warm = any(h.day and h.air >= 5 for h in days2)
        if warm and hours[0].road in ("dry", "damp"):
            until = f"Dry until {times.when(wet.time)}." if wet else "Dry for the whole week."
            add("car-wash", "Good time for a wash", until)
        return
    add("car-wash", "Wait with the wash", f"Rain or snow around {times.when(wet.time)}.")
