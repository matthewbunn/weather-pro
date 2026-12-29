"""Looks at the way to work and back as one trip, for each vehicle.

Like driving.py, nothing here knows Home Assistant. A trip meets the weather of both ends,
and the worse one counts.

How much longer it takes comes from the speeds the Federal Highway Administration collected
(Empirical Studies on the Effects of Weather on Traffic: rain 3 to 16% slower, fog 13%, snow
13 to 40%, packed snow 42%). Ice is not in there and is counted like packed snow. The limits
for low sun and for scraping are picked, not measured.
"""

from datetime import date, datetime, time as clock_time, timedelta
import math
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

from .driving import CAR, CARE, GOOD, MOTORCYCLE, NO, VERDICTS, Hour, Reason, reasons, road

SHIFTS = (-30, 30, -60, 60)  # minutes
WAYS = {"out": "on the way there", "back": "on the way home"}
LOW_SUN = 15  # degrees above the horizon
AHEAD_OF_YOU = 30  # degrees to each side
FAR_ENOUGH = 0.03  # degrees: less than about 2 miles has no clear direction
SURE_SECONDS = 3 * 86400
DAY = 86400


class End(NamedTuple):
    """The weather at one end of the trip."""

    hours: list[Hour]
    alerts: list[dict[str, Any]]


class Trip(NamedTuple):
    """One way."""

    way: str
    start: float
    minutes: int


def end(
    forecast: dict[str, Any], alerts: list[dict[str, Any]], metric: bool, now: float
) -> End:
    """Prepare the weather of one place."""
    # An alert without an end is not for next week.
    known = [a if a.get("ends") else {**a, "ends": now + DAY} for a in alerts]
    return End(road(forecast, metric, now, None), known)


def next_trips(settings: dict[str, Any], zone: ZoneInfo, now: float) -> list[Trip]:
    """Return what is left of the commute that runs now, or else the next one."""
    today = datetime.fromtimestamp(now, zone).date()
    leave = clock_time.fromisoformat(settings["leave"])
    back = clock_time.fromisoformat(settings["back"])
    minutes = settings["minutes"]

    def at(day: date, when: clock_time) -> float:
        return datetime.combine(day, when, zone).timestamp()

    # From yesterday on, for who works through the night.
    for later in range(-1, 8):
        day = today + timedelta(days=later)
        if day.weekday() not in settings["days"]:
            continue
        home = day + timedelta(days=1) if back <= leave else day
        both = [Trip("out", at(day, leave), minutes), Trip("back", at(home, back), minutes)]
        left = [trip for trip in both if trip.start + minutes * 60 > now]
        if left:
            return left
    return []


def _during(hours: list[Hour], start: float, minutes: int) -> list[Hour]:
    return [h for h in hours if h.time + 3600 > start and h.time < start + minutes * 60]


def _worst(kind: str, ends: list[End], start: float, minutes: int) -> Reason | None:
    """Return the worst of the trip, or None when all is good."""
    found = [
        one
        for place in ends
        for h in _during(place.hours, start, minutes)
        for one in reasons(kind, h, place.alerts)
    ]
    return max(found, key=lambda r: r.level, default=None)


def _level(reason: Reason | None) -> int:
    return reason.level if reason else GOOD


def _better(kind: str, ends: list[End], trip: Trip, now: float) -> float | None:
    """Return when to leave instead, up to an hour earlier or later."""
    level = _level(_worst(kind, ends, trip.start, trip.minutes))
    best = None
    for shift in SHIFTS:
        start = trip.start + shift * 60
        if start < now + 600 or not _during(ends[0].hours, start, trip.minutes):
            continue
        found = _level(_worst(kind, ends, start, trip.minutes))
        if found < level:
            best, level = start, found
    return best


def _slower(h: Hour) -> float:
    """Return the share of the speed that is lost."""
    if h.road in ("glaze", "ice"):
        return 0.42
    if h.road == "snow":
        return 0.4 if h.deep >= 8 else 0.25
    if h.falling and h.snow > 0:
        return 0.13
    if h.falling and h.rain >= 5:
        return 0.16
    if h.sight < 1600:
        return 0.13
    return 0.05 if h.falling else 0


def icy_glass(h: Hour) -> bool:
    """Tell if a car outside has something to scrape off."""
    if h.cold > 0:
        return False
    return h.snow > 0 or h.road == "glaze" or (h.dew is not None and h.dew >= h.cold)


def sun(at: float, lat: float, lon: float) -> tuple[float, float]:
    """Return how high the sun is and its compass direction, good to about a degree."""
    days = at / DAY - 10957.5  # since noon on January 1, 2000
    mean = math.radians((357.529 + 0.98560028 * days) % 360)
    along = math.radians(
        (280.459 + 0.98564736 * days) % 360 + 1.915 * math.sin(mean) + 0.02 * math.sin(2 * mean)
    )
    tilt = math.radians(23.439)
    ascension = math.atan2(math.cos(tilt) * math.sin(along), math.cos(along))
    decline = math.asin(math.sin(tilt) * math.sin(along))
    turned = math.radians((280.46062 + 360.98564737 * days + lon) % 360) - ascension
    here = math.radians(lat)
    high = math.asin(
        math.sin(here) * math.sin(decline)
        + math.cos(here) * math.cos(decline) * math.cos(turned)
    )
    way = math.atan2(
        -math.sin(turned),
        math.tan(decline) * math.cos(here) - math.sin(here) * math.cos(turned),
    )
    return math.degrees(high), math.degrees(way) % 360


def _heading(a: tuple[float, float], b: tuple[float, float]) -> float | None:
    """Return the compass direction from a to b, or None when they are close together."""
    north = b[0] - a[0]
    east = (b[1] - a[1]) * math.cos(math.radians(a[0]))
    if math.hypot(north, east) < FAR_ENOUGH:
        return None
    return math.degrees(math.atan2(east, north)) % 360


def _glare(trip: Trip, hours: list[Hour], a: tuple[float, float], b: tuple[float, float]) -> bool:
    heading = _heading(a, b) if trip.way == "out" else _heading(b, a)
    if heading is None:
        return False
    for minute in range(0, trip.minutes + 1, 10):
        at = trip.start + minute * 60
        if not any(h.time <= at < h.time + 3600 and h.code <= 2 for h in hours):
            continue
        high, way = sun(at, *a)
        aside = abs((way - heading + 180) % 360 - 180)
        if 0 < high < LOW_SUN and aside <= AHEAD_OF_YOU:
            return True
    return False


def _time(at: float, zone: ZoneInfo) -> str:
    when = datetime.fromtimestamp(at, zone)
    return f"{when.hour % 12 or 12}:{when.minute:02} {'AM' if when.hour < 12 else 'PM'}"


def _describe(
    trip: Trip, ends: list[End], points: list[tuple[float, float]], kinds: set[str], metric: bool
) -> dict[str, Any]:
    """Return what the trip looks like, whatever the vehicle."""
    near = _during(ends[0].hours, trip.start, trip.minutes)
    all_hours = [h for place in ends for h in _during(place.hours, trip.start, trip.minutes)]
    wettest = max(all_hours, key=lambda h: (h.falling, h.code))
    lost = max(_slower(h) for h in all_hours)
    extra = trip.minutes * (1 / (1 - lost) - 1)
    extra = math.ceil(extra / 5) * 5 if extra >= 2 else 0
    notes = []
    before = [h for h in ends[0].hours if trip.start - 10800 < h.time <= trip.start]
    if trip.way == "out" and kinds - {MOTORCYCLE} and any(icy_glass(h) for h in before):
        notes.append("Ice on the windshield likely: 5 minutes to scrape")
        extra += 5
    if len(points) > 1 and _glare(trip, ends[0].hours, *points):
        notes.append("Low sun in your eyes: sunglasses and a clean windshield")
    if MOTORCYCLE in kinds and not all(h.day for h in near):
        notes.append("Partly in the dark: be seen on the bike")
    air = near[0].air
    return {
        "way": trip.way,
        "start": trip.start,
        "minutes": trip.minutes,
        "temperature": air if metric else air * 1.8 + 32,
        "code": wettest.code,
        "day": near[0].day,
        "extra": extra,
        "notes": notes,
    }


def _lower(words: str) -> str:
    return words[:1].lower() + words[1:]


def _both(ways: list[dict[str, Any]]) -> str:
    """Put what is wrong on each way into one line."""
    bad = [way for way in ways if way["level"]]
    if len(bad) == 2 and bad[0]["words"] == bad[1]["words"]:
        return f"{bad[0]['words']} both ways"
    parts = [f"{way['words']} {WAYS[way['way']]}" for way in bad]
    return ", ".join(parts[:1] + [_lower(part) for part in parts[1:]])


def _pick(found: list[dict[str, Any]]) -> tuple[int, str, str]:
    """Return how good it gets, which vehicle to take, and why."""
    level = min(one["level"] for one in found)
    best = [one for one in found if one["level"] == level]
    rest = [one for one in found if one["level"] > level]
    why = [best[0]["words"]] if best[0]["words"] else []
    if len(found) == 1:
        title = VERDICTS[found[0]["kind"] == MOTORCYCLE][level]
    elif level > CARE:
        title = "Stay home if you can"
    elif not rest:
        title = "Take care in all of them" if level else "Take any of them"
    else:
        title = "Take " + " or ".join(one["name"] for one in best[:2])
        if rest[0]["words"] != best[0]["words"]:
            why.append(f"{rest[0]['name']}: {_lower(rest[0]['words'])}")
    return level, title, ". ".join(why) or "Nothing in the way, there and back"


def plan(
    settings: dict[str, Any],
    ends: list[End],
    points: list[tuple[float, float]],
    vehicles: list[dict[str, Any]],
    tz: str,
    metric: bool,
    now: float,
) -> dict[str, Any] | None:
    """Return the advice for the next commute, or None when it is too far off.

    `ends` and `points` have home first, and the other end when that is known.
    """
    zone = ZoneInfo(tz)
    trips = next_trips(settings, zone, now)
    if not trips or not all(_during(e.hours, t.start, t.minutes) for t in trips for e in ends):
        return None
    found = []
    # Without a vehicle, the advice is for any car.
    for vehicle in vehicles or [{"id": None, "name": "", "kind": CAR}]:
        kind = vehicle["kind"]
        ways = []
        for trip in trips:
            worst = _worst(kind, ends, trip.start, trip.minutes)
            instead = _better(kind, ends, trip, now) if worst else None
            ways.append(
                {
                    "way": trip.way,
                    "level": _level(worst),
                    "words": worst.words if worst else "",
                    "better": instead and f"Leaving at {_time(instead, zone)} looks better",
                }
            )
        found.append(
            {
                "id": vehicle.get("id"),
                "name": vehicle["name"],
                "kind": kind,
                "level": max(way["level"] for way in ways),
                "words": _both(ways),
                "ways": ways,
            }
        )
    level, title, why = _pick(found)
    first = datetime.fromtimestamp(trips[0].start, zone)
    away = (first.date() - datetime.fromtimestamp(now, zone).date()).days
    # A motorcycle that stays home needs no advice for the trip.
    kinds = {one["kind"] for one in found if one["kind"] != MOTORCYCLE or one["level"] < NO}
    return {
        "day": {0: "Today", 1: "Tomorrow"}.get(away, f"{first:%A}"),
        "today": away == 0,
        "level": level,
        "title": title,
        "why": why,
        "sure": trips[-1].start - now < SURE_SECONDS,
        "trips": [_describe(trip, ends, points, kinds, metric) for trip in trips],
        "vehicles": found if vehicles else [],
    }
