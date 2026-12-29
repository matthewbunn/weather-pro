"""The advice for the road, with made-up weather."""

import pytest

from custom_components.weather_pro import driving

NOW = 1798560000  # Tuesday 11 AM in New York


def weather(past=(), ahead=(), **every):
    """Return 24 dry, mild hours before now and 48 after, with the given ones changed."""
    base = {
        "temperature_2m": 68, "apparent_temperature": 68, "soil_temperature_0cm": 68,
        "dew_point_2m": 50, "precipitation": 0, "precipitation_probability": 0, "snowfall": 0,
        "snow_depth": 0, "et0_fao_evapotranspiration": 0.004, "visibility": 50000,
        "wind_gusts_10m": 5, "weather_code": 1, "is_day": 1, **every,
    }
    hours = [{**base, "time": NOW + i * 3600} for i in range(-24, 48)]
    for back, change in past:
        hours[24 - back].update(change)
    for i, change in ahead:
        hours[24 + i].update(change)
    return {"tz": "America/New_York", "minutely": [], "past": hours[:24], "hourly": hours[24:]}


def ask(kind, forecast, alerts=()):
    """Return the advice for one vehicle."""
    found = driving.report(forecast, list(alerts), [{"id": "x", "name": "V", "kind": kind}], False, NOW + 60)
    return {**found["vehicles"][0], "road": found["road"], "road_words": found["road_words"]}


RAIN = {"precipitation": 0.2, "weather_code": 63}


def test_a_dry_day_suits_everybody():
    for kind in driving.KINDS:
        found = ask(kind, weather())
        assert (found["level"], found["reasons"]) == (0, [])
    assert ask("4x4_center", weather())["mode"]["name"] == "2WD high"
    assert ask("motorcycle", weather())["mode"] is None


def test_the_road_stays_wet_after_the_rain():
    """The rain is over, but a motorcycle should wait."""
    found = ask("motorcycle", weather(past=[(1, RAIN)]))
    assert found["road"] == "wet"
    assert found["verdict"] == "Better to wait"
    assert found["reasons"][0]["words"] == "Road still wet"
    assert found["change"].startswith("Good from about ")
    assert ask("4x4_center", weather(past=[(1, RAIN)]))["mode"]["extra"] == "center unlocked"
    assert ask("4x4_part", weather(past=[(1, RAIN)]))["mode"]["name"] == "2WD high"
    assert ask("motorcycle", weather(past=[(20, RAIN)]))["level"] == 0


def test_sun_and_wind_dry_the_road_sooner():
    def dry(evaporates):
        hours = driving.road(weather(past=[(1, RAIN)], et0_fao_evapotranspiration=evaporates), False, NOW)
        return next(i for i, h in enumerate(hours) if h.road == "dry")

    assert dry(0.02) <= 3
    assert 6 <= dry(0.002) <= 20


def test_rain_now_and_rain_later():
    found = ask("motorcycle", weather(ahead=[(0, RAIN)]))
    assert (found["verdict"], found["reasons"][0]["words"]) == ("Leave it parked", "Raining")
    found = ask("motorcycle", weather(ahead=[(5, RAIN)]))
    assert (found["level"], found["change"]) == (0, "Until about 4 PM, then: Raining")


def test_rain_that_stopped_within_the_hour():
    forecast = weather(ahead=[(0, RAIN)])
    forecast["minutely"] = [{"time": NOW, "precipitation": 0}]
    assert ask("motorcycle", forecast)["reasons"][0]["words"] == "Road still wet"


def test_rain_that_freezes():
    """Wet in the evening, below freezing by now."""
    cold = {"temperature_2m": 28, "soil_temperature_0cm": 30, "dew_point_2m": 20}
    forecast = weather(past=[(3, RAIN), (2, cold), (1, cold)], ahead=[(i, cold) for i in range(48)])
    assert ask("motorcycle", forecast)["level"] == 2
    assert ask("car", forecast)["level"] == 2
    truck = ask("4x4_center", forecast)
    assert (truck["level"], truck["reasons"][0]["words"]) == (1, "Ice possible")
    assert (truck["mode"]["name"], truck["mode"]["extra"]) == ("4WD high", "lock the center if it slips")
    glaze = weather(ahead=[(0, {**cold, "precipitation": 0.05, "weather_code": 66})])
    assert ask("4x4_center", glaze)["level"] == 2


def test_snow():
    snow = {"temperature_2m": 28, "soil_temperature_0cm": 30, "snowfall": 1, "precipitation": 0.1, "weather_code": 73}
    assert ask("4x4_part", weather(past=[(1, snow)]))["mode"]["name"] == "4WD high"
    assert ask("awd", weather(past=[(1, snow)]))["level"] == 1
    deep = weather(past=[(i, {**snow, "snowfall": 3}) for i in (1, 2, 3)])
    assert ask("4x4_center", deep)["reasons"][0]["words"] == "Deep snow"


@pytest.mark.parametrize(("gust", "bike", "truck"), [(20, 0, 0), (30, 1, 0), (47, 2, 1), (60, 2, 2)])
def test_wind(gust, bike, truck):
    forecast = weather(wind_gusts_10m=gust)
    assert ask("motorcycle", forecast)["level"] == bike
    assert ask("4x4_center", forecast)["level"] == truck
    assert ask("tall", forecast)["level"] == bike


@pytest.mark.parametrize(("event", "bike", "car"), [
    ("Coastal Flood Advisory", 2, 1), ("Tornado Warning", 2, 2), ("Tornado Watch", 0, 0),
    ("Wind Advisory", 2, 1), ("Lake Wind Advisory", 0, 0), ("Freeze Warning", 0, 0),
    ("Winter Weather Advisory", 2, 1), ("Rip Current Statement", 0, 0),
])
def test_official_alerts(event, bike, car):
    alert = {"event": event, "starts": NOW - 60, "ends": NOW + 7200}
    assert ask("motorcycle", weather(), [alert])["level"] == bike
    assert ask("car", weather(), [alert])["level"] == car
    assert ask("car", weather(), [{**alert, "ends": NOW - 1}])["level"] == 0


def test_a_motorcycle_is_not_sent_out_in_the_dark():
    night = [(i, {"is_day": 0}) for i in range(4, 20)]
    forecast = weather(past=[(1, RAIN)], ahead=night, et0_fao_evapotranspiration=0.004)
    assert ask("motorcycle", forecast)["change"] == "Good from about Wed 7 AM"


def test_metric_gives_the_same_advice():
    """The same weather in the other units."""
    def to_metric(hour):
        out = dict(hour)
        for name in ("temperature_2m", "apparent_temperature", "soil_temperature_0cm", "dew_point_2m"):
            out[name] = (hour[name] - 32) / 1.8
        for name, times in (("precipitation", 25.4), ("et0_fao_evapotranspiration", 25.4), ("snowfall", 2.54),
                            ("snow_depth", 0.3048), ("visibility", 0.3048), ("wind_gusts_10m", 1.609)):
            out[name] = hour[name] * times
        return out

    one = weather(past=[(2, RAIN)], ahead=[(9, RAIN)], wind_gusts_10m=30)
    other = {**one, "past": [to_metric(h) for h in one["past"]], "hourly": [to_metric(h) for h in one["hourly"]]}
    roads = [[h.road for h in driving.road(f, m, NOW)] for f, m in ((one, False), (other, True))]
    assert roads[0] == roads[1]
    levels = [
        [h["level"] for h in driving.report(f, [], [{"name": "V", "kind": "motorcycle"}], m, NOW)["vehicles"][0]["hours"]]
        for f, m in ((one, False), (other, True))
    ]
    assert levels[0] == levels[1]


def test_missing_values_do_no_harm():
    """Not every place has every number."""
    gaps = {"soil_temperature_0cm": None, "visibility": None, "snow_depth": None, "et0_fao_evapotranspiration": None}
    assert ask("motorcycle", weather(**gaps))["level"] == 0
    assert driving.report({"tz": "UTC", "hourly": []}, [], [], False, NOW) is None
