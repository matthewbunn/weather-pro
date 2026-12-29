"""The public services Weather Pro reads. No keys and no accounts.

The place is rounded to two decimals (about half a mile) before it leaves the house.
"""

import asyncio
from datetime import datetime, timedelta
import re
from typing import Any
from urllib.parse import quote

import aiohttp

FORECAST = "https://api.open-meteo.com/v1/forecast"
AIR = "https://air-quality-api.open-meteo.com/v1/air-quality"
ALERTS = "https://api.weather.gov/alerts/active"
POINTS = "https://api.weather.gov/points"
# Says which run of the forecast radar has its pictures ready, up to 18 hours ahead.
RADAR_RUN = "https://mesonet.agron.iastate.edu/data/gis/images/4326/hrrr/refd_1080.json"
TIMEOUT = aiohttp.ClientTimeout(total=20)
# weather.gov asks every program to name itself.
AGENT = {"User-Agent": "weather-pro-home-assistant"}

CURRENT = (
    "temperature_2m,relative_humidity_2m,apparent_temperature,dew_point_2m,is_day,"
    "weather_code,cloud_cover,pressure_msl,visibility,wind_speed_10m,"
    "wind_direction_10m,wind_gusts_10m,uv_index"
)
HOURLY = (
    "temperature_2m,precipitation_probability,precipitation,weather_code,is_day,"
    "wind_speed_10m,wind_direction_10m,wind_gusts_10m,apparent_temperature,snowfall"
)
# Open-Meteo gives these for the time before each step; the app wants the time after it.
BEFORE = ("precipitation_probability", "precipitation", "snowfall")
DAILY = (
    "weather_code,temperature_2m_max,temperature_2m_min,"
    "precipitation_probability_max,precipitation_sum,sunrise,sunset,"
    "wind_speed_10m_max,wind_gusts_10m_max,uv_index_max"
)
GRID_ROWS = 9
GRID_COLS = 11
# Degrees each way: enough for the map on a wide desktop screen.
GRID_LAT = 2.6
GRID_LON = 4.5

SEVERITY = {"Extreme": 0, "Severe": 1, "Moderate": 2, "Minor": 3}


def _units(metric: bool) -> dict[str, str]:
    if metric:
        return {}
    return {
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
    }


async def _get(
    session: aiohttp.ClientSession, url: str, params: dict[str, Any], headers=None
) -> Any:
    async with session.get(
        url, params=params, headers=headers, timeout=TIMEOUT
    ) as answer:
        answer.raise_for_status()
        return await answer.json(content_type=None)


def _rows(block: dict[str, list]) -> list[dict[str, Any]]:
    """Turn columns into one record per time."""
    names = list(block)
    return [
        dict(zip(names, row, strict=True))
        for row in zip(*block.values(), strict=True)
    ]


async def forecast(
    session: aiohttp.ClientSession, lat: float, lon: float, metric: bool
) -> dict[str, Any]:
    """Read current weather, the next two hours, and 8 days by the hour."""
    place = {"latitude": round(lat, 2), "longitude": round(lon, 2)}
    raw, air = await asyncio.gather(
        _get(
            session,
            FORECAST,
            {
                **place,
                "current": CURRENT,
                "hourly": HOURLY,
                "daily": DAILY,
                "minutely_15": "precipitation",
                "forecast_minutely_15": 12,
                "past_days": 1,
                "forecast_days": 8,
                "timezone": "auto",
                "timeformat": "unixtime",
                **_units(metric),
            },
        ),
        _get(session, AIR, {**place, "current": "us_aqi"}),
        return_exceptions=True,
    )
    if isinstance(raw, BaseException):
        raise raw
    # Air quality is extra: without it the rest still shows.
    aqi = None if isinstance(air, BaseException) else air["current"].get("us_aqi")
    hourly = raw["hourly"]
    for name in BEFORE:
        hourly[name] = [*hourly[name][1:], hourly[name][-1]]
    running = raw["current"]["time"] - 3600
    yesterday, *daily = _rows(raw["daily"])
    return {
        "tz": raw["timezone"],
        "current": {**raw["current"], "aqi": aqi},
        "minutely": [
            {**step, "time": step["time"] - 900} for step in _rows(raw["minutely_15"])
        ],
        "hourly": [hour for hour in _rows(hourly) if hour["time"] > running],
        "yesterday": yesterday,
        "daily": daily,
    }


def _span(text: str) -> tuple[int, int]:
    """Read "2026-12-29T00:00:00+00:00/PT6H" as a start and an end."""
    start, length = text.split("/")
    found = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", length)
    if not found:
        raise ValueError(f"Unknown length of time: {length}")
    days, hours, minutes = (int(part or 0) for part in found.groups())
    begin = int(datetime.fromisoformat(start).timestamp())
    lasts = timedelta(days=days, hours=hours, minutes=minutes)
    return begin, begin + int(lasts.total_seconds())


async def snow_address(
    session: aiohttp.ClientSession, lat: float, lon: float
) -> str | None:
    """Find the official forecast of the place. There is none outside the United States."""
    try:
        raw = await _get(session, f"{POINTS}/{round(lat, 2)},{round(lon, 2)}", {}, AGENT)
    except aiohttp.ClientResponseError as err:
        if err.status in (400, 404):
            return None
        raise
    return raw["properties"]["forecastGridData"]


async def snow(
    session: aiohttp.ClientSession, address: str, metric: bool
) -> dict[str, Any]:
    """Read how much snow and ice the National Weather Service expects, and when.

    Snow is in inches or centimeters, ice in inches or millimeters.
    """
    raw = (await _get(session, address, {}, AGENT))["properties"]
    answer: dict[str, Any] = {}
    for name, layer, unit in (
        ("snow", "snowfallAmount", 10 if metric else 25.4),
        ("ice", "iceAccumulation", 1 if metric else 25.4),
    ):
        spans = [(*_span(v["validTime"]), v["value"] or 0) for v in raw[layer]["values"]]
        answer[name] = [[a, b, value / unit] for a, b, value in spans if value]
        if name == "snow":
            # Nothing official is known after this, which is not the same as no snow.
            answer["until"] = max((b for _, b, _ in spans), default=0)
    return answer


async def radar_run(session: aiohttp.ClientSession) -> int:
    """Return when the newest complete forecast radar was started."""
    raw = await _get(session, RADAR_RUN, {})
    return int(datetime.fromisoformat(raw["model_init_utc"]).timestamp())


def _official_page(props: dict[str, Any]) -> str:
    """Return the page people can read. The alert's own id only opens raw data."""
    office = (props.get("parameters", {}).get("AWIPSidentifier") or [""])[0][-3:]
    if len(office) != 3:
        return "https://www.weather.gov/alerts"
    return (
        "https://forecast.weather.gov/wwamap/wwatxtget.php"
        f"?cwa={quote(office)}&wwa={quote(props['event'])}"
    )


def _moment(text: str | None) -> int | None:
    return int(datetime.fromisoformat(text).timestamp()) if text else None


async def alerts(
    session: aiohttp.ClientSession, lat: float, lon: float
) -> list[dict[str, Any]]:
    """Read the active National Weather Service alerts, the worst first."""
    point = f"{round(lat, 2)},{round(lon, 2)}"
    try:
        raw = await _get(session, ALERTS, {"point": point}, AGENT)
    except aiohttp.ClientResponseError as err:
        if err.status in (400, 404):  # Outside the United States.
            return []
        raise
    found = []
    for feature in raw["features"]:
        props = feature["properties"]
        if props.get("status") != "Actual" or props.get("messageType") == "Cancel":
            continue
        found.append(
            {
                "id": props["id"],
                "replaces": [r["identifier"] for r in props.get("references") or []],
                "event": props["event"],
                "headline": props.get("headline"),
                "severity": props.get("severity"),
                "starts": _moment(props.get("onset") or props.get("effective")),
                "ends": _moment(props.get("ends") or props.get("expires")),
                "areas": props.get("areaDesc"),
                "description": props.get("description"),
                "instruction": props.get("instruction"),
                "sender": props.get("senderName"),
                "url": _official_page(props),
            }
        )
    found.sort(key=lambda a: (SEVERITY.get(a["severity"], 4), a["ends"] or 0))
    return found


async def grid(
    session: aiohttp.ClientSession,
    lat: float,
    lon: float,
    metric: bool,
    cities: list[list],
) -> dict[str, Any]:
    """Read wind and temperature around the place, for the map's layers."""
    lat, lon = round(lat, 1), round(lon, 1)
    south, west = lat - GRID_LAT, lon - GRID_LON
    points = [
        (
            south + 2 * GRID_LAT * row / (GRID_ROWS - 1),
            west + 2 * GRID_LON * col / (GRID_COLS - 1),
        )
        for row in range(GRID_ROWS)
        for col in range(GRID_COLS)
    ]
    near = nearby(cities, lat, lon)
    everywhere = points + [(c[1], c[2]) for c in near]
    raw = await _get(
        session,
        FORECAST,
        {
            "latitude": ",".join(f"{p[0]:.2f}" for p in everywhere),
            "longitude": ",".join(f"{p[1]:.2f}" for p in everywhere),
            "current": "temperature_2m,wind_speed_10m,wind_direction_10m",
            **_units(metric),
        },
    )
    now = [place["current"] for place in raw]
    return {
        "rows": GRID_ROWS,
        "cols": GRID_COLS,
        "south": south,
        "north": lat + GRID_LAT,
        "west": west,
        "east": lon + GRID_LON,
        "points": [
            [c["temperature_2m"], c["wind_speed_10m"], c["wind_direction_10m"]]
            for c in now[: len(points)]
        ],
        "cities": [
            {"name": c[0], "lat": c[1], "lon": c[2], "temp": w["temperature_2m"]}
            for c, w in zip(near, now[len(points) :], strict=True)
        ],
    }


def nearby(cities: list[list], lat: float, lon: float) -> list[list]:
    """Pick the biggest cities: a dozen close by, then a dozen farther out."""
    picked: list[list] = []
    for reach_lat, reach_lon, apart, limit in (
        (1.0, 1.2, 0.12, 12),
        (GRID_LAT, GRID_LON, 0.4, 24),
    ):
        for city in cities:  # Biggest first.
            if len(picked) >= limit:
                break
            if abs(city[1] - lat) > reach_lat or abs(city[2] - lon) > reach_lon:
                continue
            if any(
                abs(city[1] - p[1]) < apart and abs(city[2] - p[2]) < 2 * apart
                for p in picked
            ):
                continue
            picked.append(city)
    return picked
