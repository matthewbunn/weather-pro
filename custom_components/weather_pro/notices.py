"""Puts the weather of one person into short notifications."""

import time
from typing import Any

from . import house
from .people import Spot

# A phone that lies still does not say much, so only a long silence counts as old.
OLD_SECONDS = 3 * 3600
FREEZE = {False: 36, True: 2}
STORM_SECONDS = 7200
SNOW_CODES = {71, 73, 75, 77, 85, 86}


def ago(seconds: float) -> str:
    """Return a length of time in words."""
    if seconds < 5400:
        return f"{max(1, round(seconds / 60))} min ago"
    if seconds < 129600:
        return f"{round(seconds / 3600)} hours ago"
    return f"{round(seconds / 86400)} days ago"


def is_old(spot: Spot, now: float) -> bool:
    """Tell if the person may have left that place long ago."""
    return not spot.home and spot.seen is not None and now - spot.seen >= OLD_SECONDS


def place_words(spot: Spot, now: float) -> str:
    """Name the place, and say so when it may be out of date."""
    if is_old(spot, now):
        return f"{spot.name}, where your phone was {ago(now - spot.seen)}"
    return spot.name


def _coming(data: dict[str, Any], seconds: float, now: float) -> list[dict[str, Any]]:
    """Return the hours that run now or start soon."""
    return [h for h in data["hourly"] if h["time"] + 3600 > now and h["time"] < now + seconds]


def wet_kind(data: dict[str, Any]) -> str:
    """Return what falls."""
    codes = {h["weather_code"] for h in _coming(data, 3600, time.time())}
    return "Snow" if codes & SNOW_CODES else "Rain"


def state(data: dict[str, Any]) -> dict[str, Any]:
    """Return what notifications are about, to compare with what it was before."""
    now = time.time()
    vehicles = (data.get("driving") or {}).get("vehicles", [])
    return {
        "wet": house.wet_in(data["minutely"], data["metric"]) is not None,
        "storm": any((h["weather_code"] or 0) >= 95 for h in _coming(data, STORM_SECONDS, now)),
        "levels": {v["id"]: v["level"] for v in vehicles},
    }


def changes(
    data: dict[str, Any], before: dict[str, Any], after: dict[str, Any]
) -> list[dict[str, Any]]:
    """Return a notification for each thing that changed."""
    found = []
    if after["storm"] and not before["storm"]:
        found.append(_notice("storm", "Thunderstorms soon", "Expected within two hours."))
    if after["wet"] and not before["wet"]:
        kind = wet_kind(data)
        wet = house.wet_in(data["minutely"], data["metric"])
        text = f"Starts in about {wet} min." if wet else "It has started."
        found.append(_notice("rain_start", f"{kind} coming" if wet else f"{kind} now", text))
    elif before["wet"] and not after["wet"]:
        found.append(_notice("rain_stop", "Dry again", "Dry for the next half hour."))
    worse = [
        v
        for v in (data.get("driving") or {}).get("vehicles", [])
        if v["level"] > before["levels"].get(v["id"], v["level"])
    ]
    if worse:
        level = max(v["level"] for v in worse)
        title = f"{worse[0]['name']}: {worse[0]['verdict'].lower()}"
        found.append(
            {**_notice("driving", title, " ".join(vehicle_words(v) for v in worse)), "level": level}
        )
    return found


def _notice(kind: str, title: str, message: str) -> dict[str, Any]:
    return {"kind": kind, "title": title, "message": message, "level": 1}


def vehicle_words(vehicle: dict[str, Any]) -> str:
    """Return the advice for one vehicle in a sentence or two."""
    why = f" ({vehicle['reasons'][0]['words'].lower()})" if vehicle["reasons"] else ""
    return f"{vehicle['name']}: {vehicle['verdict'].lower()}{why}. {vehicle['change']}."


def briefing(data: dict[str, Any], commute: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return the numbers and texts for notifications at a fixed time."""
    now = time.time()
    today = next((d for d in data["daily"] if d["time"] + 86400 > now), data["daily"][0])
    chance = round(today["precipitation_probability_max"] or 0)

    def most(seconds: float) -> int:
        hours = _coming(data, seconds, now)
        return round(max((h["precipitation_probability"] or 0 for h in hours), default=0))

    night = [h["temperature_2m"] for h in _coming(data, 12 * 3600, now)]
    low = min((t for t in night if t is not None), default=None)
    vehicles = (data.get("driving") or {}).get("vehicles", [])
    lines = [
        f"High {round(today['temperature_2m_max'])}°, low {round(today['temperature_2m_min'])}°,"
        f" {chance}% chance of rain or snow.",
        *(vehicle_words(v) for v in vehicles),
    ]
    if commute and commute["today"]:
        extra = max(trip["extra"] for trip in commute["trips"])
        longer = f" Allow {extra} more minutes." if extra else ""
        lines.append(f"Commute: {commute['title']}. {commute['why']}.{longer}")
    soon, later = most(7200), most(14400)
    return {
        "message": "\n".join(lines),
        "high": today["temperature_2m_max"],
        "low": today["temperature_2m_min"],
        "chance": chance,
        "chance_2h": soon,
        "chance_4h": later,
        "umbrella": soon >= 40 or later >= 50,
        "low_12h": low,
        "freeze": low is not None and low < FREEZE[data["metric"]],
        "driving": [
            {"name": v["name"], "level": v["level"], "message": vehicle_words(v)} for v in vehicles
        ],
    }
