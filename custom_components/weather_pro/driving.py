"""Turns the weather of any place into driving advice for each vehicle.

Nothing here knows Home Assistant or a home: give it a forecast and the alerts of a place.

The road is a guess from the weather, not a measurement. How water leaves it follows the
Finnish road weather model RoadSurf (Geosci. Model Dev. 17, 4837, 2024): a road holds 1 mm
at most, traffic takes 14.5% of what is there each hour, and the rest evaporates. Other
limits come from the National Weather Service (46 and 58 mph gusts, black ice), Dairyland
(freezing, and 30 to 40 mph gusts, for motorcycles) and Toyota's 4Runner manuals (the 4WD
modes). Where those give a range or nothing, the careful end was picked.
"""

from dataclasses import dataclass
from datetime import datetime
import math
import re
from typing import Any
from zoneinfo import ZoneInfo

HOLDS = 1.0  # mm
TRAFFIC = math.exp(-0.145)
WET = 0.3  # mm: shining
DAMP = 0.05  # mm: dark patches
FALLING = 0.1  # mm in an hour
FREEZING_RAIN = {56, 57, 66, 67}
AHEAD = 48

GOOD, CARE, NO = 0, 1, 2

MOTORCYCLE = "motorcycle"
CAR = "car"
AWD = "awd"
PART_TIME = "4x4_part"
CENTER = "4x4_center"
TALL = "tall"  # vans, campers and anything with a trailer
KINDS = (MOTORCYCLE, CAR, AWD, PART_TIME, CENTER, TALL)

VERDICTS = {
    True: ("Good to ride", "Ride with care", "Leave it parked"),
    False: ("Good to go", "Take care", "Stay home"),
}


@dataclass(slots=True)
class Hour:
    """One hour on the road, in metric except for gusts."""

    time: int
    day: bool
    code: int
    chance: float
    rain: float  # mm
    snow: float  # cm falling
    lying: float  # cm on the ground
    dries: float  # mm
    air: float
    cold: float  # the colder of air and ground: bridges follow the air
    dew: float | None
    feels: float
    gust: float  # mph
    gust_words: str
    sight: float  # meters
    road: str = "dry"
    falling: bool = False
    near_ice: bool = False
    deep: float = 0.0


@dataclass(slots=True)
class Reason:
    """Something that speaks against going."""

    level: int
    key: str
    words: str
    tip: str


def _hour(raw: dict[str, Any], metric: bool) -> Hour:
    def celsius(name: str) -> float | None:
        value = raw.get(name)
        return value if value is None or metric else (value - 32) / 1.8

    def much(name: str, imperial: float, default: float = 0) -> float:
        value = raw.get(name)
        if value is None:
            return default
        return value if metric else value * imperial

    air = celsius("temperature_2m")
    ground = celsius("soil_temperature_0cm")
    feels = celsius("apparent_temperature")
    gust = raw.get("wind_gusts_10m") or 0
    return Hour(
        time=raw["time"],
        day=bool(raw.get("is_day")),
        code=raw.get("weather_code") or 0,
        chance=raw.get("precipitation_probability") or 0,
        rain=much("precipitation", 25.4),
        snow=much("snowfall", 2.54),
        # Snow on the ground is in meters or feet.
        lying=much("snow_depth", 0.3048) * 100,
        dries=max(0, much("et0_fao_evapotranspiration", 25.4)),
        air=air,
        cold=air if ground is None else min(air, ground),
        dew=celsius("dew_point_2m"),
        feels=air if feels is None else feels,
        gust=gust / 1.609 if metric else gust,
        gust_words=f"Gusts of {round(gust)} {'km/h' if metric else 'mph'}",
        sight=much("visibility", 0.3048, math.inf),
    )


def road(
    forecast: dict[str, Any], metric: bool, now: float, ahead: int | None = AHEAD
) -> list[Hour]:
    """Work out the road from the hour that runs now, from the rain before it on.

    `ahead` is for how many hours. None gives all there are.
    """
    step = next(
        (s for s in forecast.get("minutely", []) if s["time"] <= now < s["time"] + 900),
        None,
    )
    water = snow = 0.0
    found = []
    for raw in [*forecast.get("past", []), *forecast["hourly"]]:
        if raw.get("temperature_2m") is None:
            continue
        h = _hour(raw, metric)
        h.falling = h.rain >= FALLING
        if step and h.time <= now < h.time + 3600:
            # The quarter of an hour knows better whether it falls right now.
            h.falling = (step["precipitation"] or 0) >= (0.1 if metric else 0.004)
        frozen = h.cold <= 0
        # Old snow keeps wetting the road.
        water = min(HOLDS, max(water, 0.2 if h.lying >= 1 else 0) + h.rain)
        snow += h.snow
        if h.code in FREEZING_RAIN and h.rain > 0:
            h.road = "glaze"
        elif snow >= 0.5:
            h.road = "snow"
        elif frozen and water >= DAMP:
            h.road = "ice"
        elif frozen and h.dew is not None and h.dew >= h.cold:
            h.road = "frost"
        elif h.falling or water >= WET:
            h.road = "wet"
        elif water >= DAMP:
            h.road = "damp"
        h.near_ice = h.cold <= 2 and h.road in ("wet", "damp")
        h.deep = snow
        if h.time + 3600 > now:
            found.append(h)
        # What is left when the hour is over. Ice does not evaporate.
        water = max(0, water - (0 if frozen else h.dries)) * TRAFFIC
        snow *= math.exp(-0.05 if frozen else -0.45)
    return found[:ahead]


def temperatures(hours: list[dict[str, Any]], metric: bool) -> list[float]:
    """Return the air temperature of each hour in °C."""
    return [_hour(h, metric).air for h in hours if h.get("temperature_2m") is not None]


# Official alerts that matter on the road: how bad on a motorcycle, and in the rest.
ALERTS = (
    (
        r"tornado|extreme wind|blizzard|ice storm|flash flood|hurricane|tropical storm"
        r"|winter storm|snow squall|storm surge",
        NO,
        NO,
    ),
    (
        r"flood|high wind|severe thunderstorm|winter weather|freezing (rain|drizzle|fog)"
        r"|dense fog|^wind advisory",
        NO,
        CARE,
    ),
)


def _alert_reasons(alerts: list[dict[str, Any]], h: Hour, bike: bool) -> list[Reason]:
    found = []
    for alert in alerts:
        event = alert["event"]
        if not re.search(r"warning|advisory|emergency", event, re.I):
            continue
        if (alert.get("starts") or 0) >= h.time + 3600:
            continue
        if (alert.get("ends") or math.inf) <= h.time:
            continue
        for pattern, for_bike, for_rest in ALERTS:
            if re.search(pattern, event, re.I):
                tip = "Read the alert before you go."
                if re.search("flood|surge", event, re.I):
                    tip = "Turn around at water over the road. You can’t see how deep it is."
                found.append(Reason(for_bike if bike else for_rest, "alert", event, tip))
                break
    return found


def reasons(kind: str, h: Hour, alerts: list[dict[str, Any]]) -> list[Reason]:
    """Return all that speaks against going in this hour, the worst first."""
    bike = kind == MOTORCYCLE
    grip = kind in (AWD, PART_TIME, CENTER)
    found = _alert_reasons(alerts, h, bike)

    def add(level: int, key: str, words: str, tip: str) -> None:
        found.append(Reason(level, key, words, tip))

    care = NO if bike else CARE
    stop = (
        "All four wheels help you get going, not stop. Leave much more room."
        if grip
        else "Leave much more room to stop. No sudden moves."
    )
    if h.road == "glaze":
        add(NO, "ice", "Freezing rain", "Nothing grips on this. Wait until it has melted.")
    elif h.road == "ice":
        add(
            CARE if grip else NO,
            "ice",
            "Ice possible",
            "Black ice looks like a wet road." if bike else f"Bridges freeze first. {stop}",
        )
    elif h.road == "frost":
        add(care, "ice", "Frost possible", "Bridges and shade freeze first.")
    elif h.road == "snow":
        deep = h.deep >= (20 if grip else 8)
        words = "Deep snow" if deep else "Snow on the road"
        add(NO if deep or bike else CARE, "snow", words, stop)
    elif h.near_ice:
        add(care, "ice", "Wet and near freezing", "Black ice can form, on bridges first.")

    if h.code >= 95:
        tip = (
            "There is no shelter from lightning on a bike."
            if bike
            else "If it gets bad, park away from trees and sit it out inside."
        )
        add(care, "storm", "Thunderstorms", tip)
    if h.falling and h.road == "wet":
        if bike:
            tip = "The first rain lifts oil, and paint and metal get slick."
            add(NO, "rain", "Raining", tip)
        elif h.rain >= 5:
            tip = "Slow down so the tires don’t float. Cruise control off."
            add(CARE, "rain", "Heavy rain", tip)
    elif bike and h.road == "wet":
        add(CARE, "wet", "Road still wet", "Watch painted lines, metal covers and leaves.")
    elif bike and h.road == "damp":
        add(CARE, "wet", "Damp patches", "Shade and corners dry last.")
    if bike and not h.falling and h.chance >= 40:
        tip = "Pack rain gear, or stay close to home."
        add(CARE, "chance", f"{round(h.chance)}% chance of rain", tip)

    windy, wild = {MOTORCYCLE: (25, 40), TALL: (30, 46)}.get(kind, (46, 58))
    if h.gust >= wild:
        tip = (
            "They can push you out of your lane."
            if bike
            else "They can tip or push a tall vehicle."
            if kind == TALL
            else "Trees and power lines can come down."
        )
        add(NO, "wind", h.gust_words, tip)
    elif h.gust >= windy:
        tip = (
            "Loose grip on the bars, and room on both sides."
            if bike
            else "Both hands on the wheel, most of all on bridges."
        )
        add(CARE, "wind", h.gust_words, tip)

    if h.sight < 400:
        add(care, "fog", "Thick fog", "Low beams, and slow enough to stop in what you see.")
    elif h.sight < 1600:
        add(CARE, "fog", "Fog", "Low beams and more distance.")

    if bike and h.air <= 0:
        add(NO, "cold", "Below freezing", "Tires stay hard, and hidden ice is likely.")
    elif bike and h.air <= 5:
        tip = "Easy on the first few miles, and dress for the wind chill."
        add(CARE, "cold", "Cold tires", tip)
    if bike and h.feels >= 38:
        add(CARE, "hot", "Very hot", "Drink water and take breaks. Keep the gear on.")
    found.sort(key=lambda r: -r.level)
    return found


def mode(kind: str, h: Hour) -> dict[str, str] | None:
    """Return the mode of a 4x4 that suits the road. 2WD is the usual one."""
    if kind not in (PART_TIME, CENTER):
        return None
    if h.road in ("snow", "ice", "glaze"):
        if kind == CENTER:
            return {
                "name": "4WD high",
                "extra": "lock the center if it slips",
                "tip": "Unlock the center on clear pavement, or it can damage the drivetrain.",
            }
        return {
            "name": "4WD high",
            "extra": "while it is slippery",
            "tip": "Back to 2WD on clear road. This system binds on dry pavement.",
        }
    if h.road in ("wet", "frost") or h.near_ice:
        if kind == CENTER:
            return {
                "name": "4WD high",
                "extra": "center unlocked",
                "tip": "Steadier than 2WD on a slick road. If you stay in 2WD, go"
                " easy on the gas in turns: the back can step out.",
            }
        return {
            "name": "2WD high",
            "extra": "easy on the gas",
            "tip": "The back can step out in turns. Use 4WD only where it is slippery"
            " all the way.",
        }
    tip = "Two-wheel drive is fine on this road."
    if kind == CENTER:
        tip += " So is 4WD, as long as the center is unlocked."
    return {"name": "2WD high", "extra": "", "tip": tip}


ROADS = {
    "dry": "Dry",
    "damp": "Damp patches",
    "wet": "Still wet",
    "frost": "Frost possible",
    "ice": "Ice possible",
    "glaze": "Freezing rain",
    "snow": "Snow on the road",
}


def _clock(hours: list[Hour], timezone: str):
    zone = ZoneInfo(timezone)

    def words(i: int) -> str:
        at = datetime.fromtimestamp(hours[i].time, zone)
        text = f"{at.hour % 12 or 12} {'AM' if at.hour < 12 else 'PM'}"
        far = hours[i].time - hours[0].time >= 64800
        return f"{at:%a} {text}" if far else text

    return words


def _road_words(hours: list[Hour], clock) -> str:
    now = hours[0]
    words = "Wet, and it is raining" if now.road == "wet" and now.falling else ROADS[now.road]
    if now.road == "dry":
        i = next((i for i, h in enumerate(hours) if h.road != "dry"), None)
        return f"{words} until about {clock(i)}" if i else f"{words} for the next two days"
    dry = _first(hours, lambda h: h.road == "dry")
    return f"{words}. Dry around {clock(dry)}" if dry else f"{words}. No dry spell in sight"


def _first(items: list, fits) -> int | None:
    """Return the first of two in a row that fit, after the one that runs now."""
    return next(
        (i for i in range(1, len(items) - 1) if fits(items[i]) and fits(items[i + 1])), None
    )


def _advise(
    vehicle: dict[str, Any], hours: list[Hour], alerts: list[dict[str, Any]], clock
) -> dict[str, Any]:
    kind = vehicle["kind"]
    bike = kind == MOTORCYCLE
    lists = [reasons(kind, h, alerts) for h in hours]
    levels = [found[0].level if found else GOOD for found in lists]
    level = levels[0]
    if level == GOOD:
        worse = next((i for i, one in enumerate(levels) if one > GOOD), None)
        change = (
            f"Until about {clock(worse)}, then: {lists[worse][0].words}"
            if worse
            else "All good for the next two days"
        )
    else:
        # A motorcycle is not sent out in the dark.
        pairs = [
            (one, h.day or not bike) for one, h in zip(levels, hours, strict=True)
        ]
        good = _first(pairs, lambda p: p[0] == GOOD and p[1])
        less = _first(pairs, lambda p: p[0] < level and p[1])
        if good:
            change = f"Good from about {clock(good)}"
        elif less:
            change = f"Better, not perfect, from about {clock(less)}"
        else:
            change = "No better time in the next two days"
    verdict = VERDICTS[bike][level]
    if bike and level == CARE and lists[0][0].key == "wet":
        # A wet road is worth waiting for. Cold and wind take care instead.
        verdict = "Better to wait"
    return {
        "id": vehicle.get("id"),
        "name": vehicle["name"],
        "kind": kind,
        "level": level,
        "verdict": verdict,
        "reasons": [{"level": r.level, "words": r.words, "tip": r.tip} for r in lists[0]],
        "change": change,
        "mode": mode(kind, hours[0]),
        "hours": [
            {"time": h.time, "level": one, "words": found[0].words if found else ""}
            for h, one, found in zip(hours, levels, lists, strict=True)
        ],
    }


def report(
    forecast: dict[str, Any],
    alerts: list[dict[str, Any]],
    vehicles: list[dict[str, Any]],
    metric: bool,
    now: float,
) -> dict[str, Any] | None:
    """Return the road and the advice for each vehicle, or None without weather.

    `forecast` and `alerts` are what sources.forecast and sources.alerts return, for any
    place. A vehicle has a `name`, a `kind` out of KINDS, and may have an `id`.
    """
    hours = road(forecast, metric, now)
    if len(hours) < 3:
        return None
    clock = _clock(hours, forecast["tz"])
    return {
        "road": hours[0].road,
        "road_words": _road_words(hours, clock),
        "vehicles": [_advise(vehicle, hours, alerts, clock) for vehicle in vehicles],
    }
