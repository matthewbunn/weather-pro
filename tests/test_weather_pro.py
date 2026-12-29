"""Weather Pro inside a real Home Assistant, with made-up weather."""

from datetime import timedelta
import time
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.weather_pro import sources as services
from custom_components.weather_pro.vehicles import Garage, vehicles_for

FORECAST = {"tz": "UTC", "current": {}, "minutely": [], "hourly": [], "daily": []}


def alert(name, replaces=()):
    """Return one alert."""
    return {
        "id": name, "replaces": list(replaces), "event": "Wind Advisory",
        "severity": "Moderate", "headline": "Wind", "url": "https://www.weather.gov",
        "ends": time.time() + 86400,
    }


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    """Let Home Assistant see this repository."""


@pytest.fixture
async def sources(hass):
    """Set the app up, with one alert already active."""
    assert await async_setup_component(hass, "http", {})
    with (
        patch.object(services, "forecast", AsyncMock(return_value=FORECAST)) as forecast,
        patch.object(services, "alerts", AsyncMock(return_value=[alert("a")])) as alerts,
        patch.object(services, "snow_address", AsyncMock(return_value=None)),
        patch.object(services, "radar_run", AsyncMock(side_effect=TimeoutError)),
        patch("homeassistant.components.panel_custom.async_register_panel"),
        patch("homeassistant.components.frontend.async_remove_panel"),
    ):
        entry = MockConfigEntry(
            domain="weather_pro", data={"name": "Home", "latitude": 1.0, "longitude": 2.0}
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        yield forecast, alerts


async def later(hass):
    """Let the next refresh happen."""
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=3))
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_only_new_alerts_are_told(hass, sources):
    """Neither the ones found at the start nor a new wording are news."""
    _, alerts = sources
    told = async_capture_events(hass, "weather_pro_new_alert")
    alerts.return_value = [alert("a2", ["a"])]
    await later(hass)
    assert not told
    alerts.return_value = [alert("a2", ["a"]), alert("b")]
    await later(hass)
    await later(hass)
    assert [e.data["id"] for e in told] == ["b"]
    assert told[0].data["url"] == "/weather-pro/alert/b"


async def test_alerts_stay_when_the_service_is_down(hass, sources, hass_client):
    """A failure must not look like the all-clear."""
    _, alerts = sources
    alerts.side_effect = TimeoutError
    await later(hass)
    client = await hass_client()
    data = await (await client.get("/api/weather_pro/data")).json()
    assert [a["id"] for a in data["alerts"]] == ["a"]
    assert data["alerts_ok"] is False


async def test_who_may_read_what(hass, sources, hass_client_no_auth):
    """The app's files are open, the home's weather is not."""
    client = await hass_client_no_auth()
    assert (await client.get("/api/weather_pro/data")).status == 401
    assert (await client.get("/api/weather_pro/grid")).status == 401
    page = await client.get("/weather-pro-app/")
    assert page.status == 200
    assert "weather-pro-app" in await page.text()
    again = await client.get("/weather-pro-app/", headers={"If-None-Match": page.headers["ETag"]})
    assert again.status == 304
    assert (await client.get("/weather-pro-app/manifest.json")).status == 404


def wet(minutes):
    """Return a forecast that gets wet that many minutes from now."""
    start = time.time() + minutes * 60
    return {**FORECAST, "minutely": [
        {"time": start - 900, "precipitation": 0}, {"time": start, "precipitation": 0.5},
    ]}


async def test_open_windows_are_told_once_before_rain(hass, sources, hass_client):
    """Only while it is about to rain, and only what is open."""
    forecast, _ = sources
    told = async_capture_events(hass, "weather_pro_open_in_rain")
    window = {"device_class": "window", "friendly_name": "Kitchen"}
    hass.states.async_set("binary_sensor.kitchen", "on", window)
    hass.states.async_set("binary_sensor.attic", "off", window)
    hass.states.async_set("binary_sensor.cellar", "unavailable", window)
    hass.states.async_set("binary_sensor.front", "on", {"device_class": "door"})
    client = await hass_client()

    async def shown():
        return (await (await client.get("/api/weather_pro/data")).json())["house"]

    coordinator = hass.config_entries.async_entries("weather_pro")[0].runtime_data
    for minutes, count in ((120, 0), (20, 1), (15, 1)):
        forecast.return_value = wet(minutes)
        coordinator._readings[0].forecast_at = 0
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        assert len(told) == count
    assert told[0].data["names"] == ["Kitchen"]
    assert (await shown())["open"] == ["Kitchen"]
    hass.states.async_set("binary_sensor.kitchen", "off", window)
    assert await shown() is None


async def test_picking_what_to_watch(hass, sources):
    """The form starts with what was found, and an empty list means none."""
    hass.states.async_set("cover.garage", "open", {"device_class": "garage"})
    entry = hass.config_entries.async_entries("weather_pro")[0]
    form = await hass.config_entries.options.async_init(entry.entry_id)
    (field,) = form["data_schema"].schema
    assert field.description["suggested_value"] == ["cover.garage"]
    await hass.config_entries.options.async_configure(form["flow_id"], {})
    await hass.async_block_till_done()
    assert entry.options == {"watched": []}
    entry.runtime_data._readings[0].forecast = wet(5)
    assert entry.runtime_data.house() is None


async def test_snow_in_inches():
    """Lengths of time are read, zeros are dropped, and how far it goes is kept."""
    raw = {"properties": {
        "snowfallAmount": {"values": [
            {"validTime": "2026-12-29T00:00:00+00:00/PT6H", "value": 50.8},
            {"validTime": "2026-12-29T06:00:00+00:00/P1DT6H", "value": 0},
        ]},
        "iceAccumulation": {"values": []},
    }}
    with patch.object(services, "_get", AsyncMock(return_value=raw)):
        found = await services.snow(None, "", False)
    start = 1798502400
    assert found == {"snow": [[start, start + 21600, 2.0]], "ice": [], "until": start + 129600}


async def test_amounts_belong_to_the_time_after_each_step():
    """Open-Meteo gives rain for the time before."""
    now = 1798502400
    raw = {
        "timezone": "UTC", "current": {"time": now},
        "minutely_15": {"time": [now, now + 900], "precipitation": [1, 2]},
        "hourly": {
            "time": [now - 7200, now, now + 3600], "precipitation_probability": [1, 2, 3],
            "precipitation": [1, 2, 3], "snowfall": [1, 2, 3], "weather_code": [7, 8, 9],
            "et0_fao_evapotranspiration": [1, 2, 3],
        },
        "daily": {"time": [now - 86400, now]},
    }
    with patch.object(services, "_get", AsyncMock(side_effect=[raw, TimeoutError()])):
        found = await services.forecast(None, 1, 2, True)
    assert [step["time"] for step in found["minutely"]] == [now - 900, now]
    assert [(h["time"], h["precipitation_probability"], h["weather_code"]) for h in found["hourly"]] == [
        (now, 3, 8), (now + 3600, 3, 9),
    ]
    assert [h["time"] for h in found["past"]] == [now - 7200]
    assert found["yesterday"]["time"] == now - 86400
    assert [day["time"] for day in found["daily"]] == [now]


async def test_the_map_is_read_where_it_is_looked_at(hass, sources, hass_client):
    """The view is covered, kept, and never costs the forecast its share."""
    client = await hass_client()
    read = []

    async def answer(session, area, metric):
        read.append(area)
        return {**area.box._asdict()}

    async def look(south, west, north, east):
        url = f"/api/weather_pro/grid?south={south}&west={west}&north={north}&east={east}"
        got = await client.get(url)
        return got.status, await got.json() if got.status == 200 else None

    with patch.object(services, "grid", answer):
        assert (await look(0.5, 1.5, 1.5, 2.5))[1]["north"] == 3.6  # around the home
        view = (28, -95, 48, -65)  # the eastern United States on a phone
        _, found = await look(*view)
        assert services.Box(**found).covers(services.Box(*view))
        assert read[1].rows * read[1].cols <= 130
        assert read[1].step <= 4
        assert 10 <= len(read[1].cities) <= 24
        await look(29, -94, 48, -66)
        assert len(read) == 2  # a small move costs nothing
        await look(40, -76, 41, -75)
        assert len(read) == 3  # a close look is read finer
        assert read[2].step == 0.5
        assert (await look(-85, -180, 85, 180))[0] == 200
        with patch("custom_components.weather_pro.coordinator.PLACES_A_DAY", 0):
            assert (await look(50, 0, 51, 1))[0] == 503
    for wrong in ((5, 0, 1, 1), ("nan", 0, 1, 1), (0, 0, 1, 500)):
        assert (await look(*wrong))[0] == 400



async def test_everybody_keeps_their_own_vehicles(
    hass, sources, hass_client, hass_admin_user, hass_read_only_access_token
):
    """Added in the app, by anybody with an account, and seen by nobody else."""
    data = hass.config_entries.async_entries("weather_pro")[0].runtime_data.data
    now = time.time()
    data["hourly"] = [{"time": now + i * 3600, "temperature_2m": 60} for i in range(5)]
    data["past"] = []
    mine = await hass_client()
    theirs = await hass_client(hass_read_only_access_token)
    url = "/api/weather_pro/vehicles"

    async def shown(client):
        got = await (await client.get("/api/weather_pro/data")).json()
        assert "past" not in got
        return [(v["name"], v["kind"]) for v in got["driving"]["vehicles"]]

    assert await shown(mine) == []
    assert (await mine.post(url, json={"name": " Van ", "kind": "tall"})).status == 200
    assert (await theirs.post(url, json={"name": "Bike", "kind": "motorcycle"})).status == 200
    assert await shown(mine) == [("Van", "tall")]
    assert await shown(theirs) == [("Bike", "motorcycle")]

    known = vehicles_for(hass, None, hass_admin_user.id)[0]["id"]
    assert (await theirs.post(f"{url}/{known}", json={"name": "X", "kind": "car"})).status == 409
    assert (await theirs.delete(f"{url}/{known}")).status == 200
    assert await shown(mine) == [("Van", "tall")]
    assert (await mine.post(f"{url}/{known}", json={"name": "Car", "kind": "awd"})).status == 200
    assert await shown(mine) == [("Car", "awd")]

    again = Garage(hass)  # after a restart
    await again.async_load()
    assert again.of(hass_admin_user.id) == [{"id": known, "name": "Car", "kind": "awd"}]
    assert (await mine.delete(f"{url}/{known}")).status == 200
    assert await shown(mine) == []


async def test_wrong_vehicles_are_refused(hass, sources, hass_client, hass_client_no_auth):
    """No name, an unknown kind, too many, or not signed in."""
    client = await hass_client()
    url = "/api/weather_pro/vehicles"
    good = {"name": "Car", "kind": "car"}
    for wrong in ({}, {**good, "name": "  "}, {**good, "kind": "boat"}, {**good, "name": "x" * 41}, [1]):
        assert (await client.post(url, json=wrong)).status == 400
    assert (await client.post(url, data="nonsense")).status == 400
    assert [(await client.post(url, json=good)).status for _ in range(11)] == [200] * 10 + [409]
    assert (await (await hass_client_no_auth()).post(url, json=good)).status == 401
