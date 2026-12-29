"""The commute, the week ahead and the tips, with made-up weather."""

from datetime import datetime
import math
from zoneinfo import ZoneInfo

import pytest

from custom_components.weather_pro import commute, driving, outlook

ZONE = ZoneInfo("America/New_York")
MONDAY = int(datetime(2026, 6, 1, 0, tzinfo=ZONE).timestamp())
WORK = {"days": [0, 1, 2, 3, 4], "leave": "07:30", "back": "17:00", "minutes": 30}
BIKE = {"id": "b", "name": "Bike", "kind": "motorcycle"}
TRUCK = {"id": "t", "name": "Truck", "kind": "4x4_center"}
RAIN = {"precipitation": 0.1, "weather_code": 63}
SPOTS = [(36.0, -76.0), (36.0, -76.3)]  # work is west of home


def at(day, hour):
    """Return a time, in days from Monday."""
    return MONDAY + day * 86400 + hour * 3600


def weather(changes=(), **every):
    """Return eight mild days from Monday on. `changes` go by hours from the start."""
    hours = []
    for i in range(192):
        hours.append({
            "time": MONDAY + i * 3600, "temperature_2m": 68, "apparent_temperature": 68,
            "dew_point_2m": 40, "precipitation": 0, "precipitation_probability": 0, "snowfall": 0,
            "et0_fao_evapotranspiration": 0.01, "visibility": 50000, "wind_gusts_10m": 5,
            "weather_code": 3, "is_day": int(6 <= i % 24 < 20), **every,
        })
    for i, change in changes:
        hours[i].update(change)
    return {"tz": "America/New_York", "minutely": [], "past": [], "hourly": hours}


def plan(now, *forecasts, settings=WORK, vehicles=(BIKE, TRUCK), alerts=()):
    """Return the advice for the next commute."""
    ends = [commute.end(f, list(alerts), False, now) for f in forecasts]
    return commute.plan(settings, ends, SPOTS[: len(ends)], list(vehicles), "America/New_York", False, now)


def test_a_dry_day_and_which_day():
    found = plan(at(0, 6), weather())
    assert (found["day"], found["level"], found["title"]) == ("Today", 0, "Take any of them")
    assert [t["way"] for t in found["trips"]] == ["out", "back"]
    assert [t["extra"] for t in found["trips"]] == [0, 0]
    assert round(found["trips"][0]["temperature"]) == 68
    assert [t["way"] for t in plan(at(0, 12), weather())["trips"]] == ["back"]
    assert plan(at(0, 18), weather())["day"] == "Tomorrow"
    assert plan(at(4, 18), weather())["day"] == "Monday"


def test_rain_on_the_way_home_counts_in_the_morning():
    found = plan(at(0, 6), weather([(17, RAIN)]))
    assert found["title"] == "Take Truck"
    assert found["why"] == "Bike: raining on the way home"
    bike = found["vehicles"][0]
    assert [w["level"] for w in bike["ways"]] == [0, 2]
    assert bike["ways"][1]["better"] == "Leaving at 4:30 PM looks better"
    assert found["trips"][1]["extra"] == 0  # 5% of half an hour is nothing


def test_what_is_wrong_on_each_way():
    fog = {"visibility": 300}
    bike = plan(at(0, 6), weather([(7, fog), (17, RAIN)]))["vehicles"][0]
    assert bike["words"] == "Thick fog on the way there, raining on the way home"
    bike = plan(at(0, 6), weather([(7, fog), (17, fog)]))["vehicles"][0]
    assert bike["words"] == "Thick fog both ways"


def test_rain_at_work_counts_too():
    found = plan(at(0, 6), weather(), weather([(7, RAIN), (8, RAIN)]))
    assert found["vehicles"][0]["ways"][0]["words"] == "Raining"


def test_the_night_shift():
    night = {**WORK, "days": [0], "leave": "22:00", "back": "06:00"}
    found = plan(at(1, 1), weather(), settings=night)
    assert [(t["way"], t["start"]) for t in found["trips"]] == [("back", at(1, 6))]
    assert found["day"] == "Today"


def test_snow_takes_longer_and_glass_freezes():
    cold = [(i, {"temperature_2m": 25, "dew_point_2m": 25}) for i in range(24)]
    snow = {"snowfall": 1, "precipitation": 0.1, "weather_code": 73, "temperature_2m": 25}
    found = plan(at(0, 5), weather([*cold, (6, snow), (7, snow)]), vehicles=[TRUCK])
    assert found["trips"][0]["extra"] >= 15
    assert "windshield" in found["trips"][0]["notes"][0]
    assert found["title"] == "Take care"


def test_no_vehicles_and_no_weather():
    found = plan(at(0, 6), weather(), vehicles=[])
    assert (found["title"], found["vehicles"]) == ("Good to go", [])
    short = weather()
    short["hourly"] = short["hourly"][:10]
    assert plan(at(0, 6), short) is None


def test_where_the_sun_is():
    # Noon in summer at Greenwich, and the sunrise and sunset of an equinox.
    high, way = commute.sun(datetime(2026, 6, 21, 12, 2, tzinfo=ZoneInfo("UTC")).timestamp(), 51.48, 0)
    assert math.isclose(high, 61.96, abs_tol=0.3)
    assert math.isclose(way, 180, abs_tol=1.5)
    high, way = commute.sun(datetime(2026, 3, 20, 18, 7, tzinfo=ZoneInfo("UTC")).timestamp(), 0, 0)
    assert abs(high) < 1.5
    assert math.isclose(way, 270, abs_tol=1)


def test_low_sun_in_your_eyes():
    """Work is in the west, so an evening trip there drives into the sun."""
    early = {**WORK, "leave": "18:45", "back": "23:00"}
    clear = weather(weather_code=0)
    notes = lambda f, s: plan(at(0, 5), f, f, settings=s)["trips"][0]["notes"]  # noqa: E731
    assert any("sun" in n for n in notes(clear, early))
    assert not any("sun" in n for n in notes(weather(), early))  # clouds
    assert not any("sun" in n for n in notes(clear, {**WORK, "leave": "06:30"}))  # behind


def ahead(forecast, vehicles, past=(), now=MONDAY + 7 * 3600, alerts=()):
    """Return the week and the titles of the tips."""
    hours = driving.road(forecast, False, now, None)
    times = outlook.Times("America/New_York", now)
    tips = outlook.tips(hours, list(past), vehicles, False, times)
    return outlook.week(hours, list(alerts), vehicles, times), [t["title"] for t in tips]


def test_the_week():
    wet = [(i, RAIN) for i in range(24, 48)]
    warm = [(i, {"apparent_temperature": 72}) for i in range(72, 96)]
    week, _ = ahead(weather([*wet, *warm]), [BIKE, TRUCK])
    assert [d["name"] for d in week["days"]][:3] == ["Mon", "Tue", "Wed"]
    assert [d["sure"] for d in week["days"]] == [True] * 4 + [False] * 4
    bike, truck = (v["days"] for v in week["vehicles"])
    assert (bike[1]["level"], bike[1]["words"]) == (2, "Raining")
    assert bike[0] == {"level": 0, "words": "Good all day"}
    assert truck[1]["level"] == 0
    assert week["best"] == "Best day to ride: Thursday"
    assert ahead(weather(), [TRUCK])[0]["best"] is None
    assert ahead(weather(), [])[0] is None


def test_an_alert_without_an_end_is_not_for_the_week():
    alert = {"event": "Flood Warning", "starts": None, "ends": None}
    assert ahead(weather(), [BIKE], alerts=[alert])[0]["vehicles"][0]["days"][5]["level"] == 0


def test_a_good_part_of_a_bad_day():
    week, _ = ahead(weather([(i, RAIN) for i in range(24 + 7, 24 + 13)]), [BIKE])
    assert week["vehicles"][0]["days"][1]["words"].endswith("PM to 9 PM")


@pytest.mark.parametrize(("changes", "vehicles", "past", "wanted"), [
    ([], [], [], "Good time for a wash"),
    ([(20, RAIN)], [TRUCK], [], "Wait with the wash"),
    ([(20, RAIN)], [BIKE], [], "Cover the bike before 8 PM"),
    ([(20, {**RAIN, "precipitation": 0.5})], [], [], "Heavy rain around 8 PM"),
    ([(20, {"wind_gusts_10m": 50})], [], [], "Park away from trees"),
    ([(15, {"temperature_2m": 95})], [TRUCK], [], "A parked car gets dangerously hot"),
    ([(30, {"temperature_2m": 28, "dew_point_2m": 28})], [], [], "Ice on the windshield tomorrow morning"),
    ([(30, {"temperature_2m": 5})], [], [], "Down to 5° tomorrow 6 AM"),
    ([(30, {"temperature_2m": 40})], [], [20.0], "Tires will lose about 2 psi"),
])
def test_tips(changes, vehicles, past, wanted):
    assert wanted in ahead(weather(changes), vehicles, past)[1]


def test_tips_leave_out_what_does_not_fit():
    icy = [(i, {"temperature_2m": 5, "dew_point_2m": 5}) for i in range(24, 40)]
    titles = ahead(weather([(26, RAIN), *icy]), [BIKE])[1]
    assert not any("windshield" in t for t in titles)
    assert len(ahead(weather([(20, {**RAIN, "wind_gusts_10m": 60}), *icy]), [BIKE, TRUCK], [20.0])[1]) == 4
