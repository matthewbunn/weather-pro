"""Everybody gets the weather, the alerts and the advice for where they are."""

import time
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)

from homeassistant.core import Context
from homeassistant.setup import async_setup_component

from custom_components.weather_pro import notices, people, sources as services
from custom_components.weather_pro.commutes import Commutes

NOW = 1798502400
RICHMOND = (37.54, -77.44)
NORFOLK = (36.85, -76.29)


def alert(name, severity="Severe"):
    """Return one alert."""
    return {
        "id": name, "replaces": [], "event": f"Warning {name}", "severity": severity,
        "headline": None, "url": "https://www.weather.gov", "starts": None,
        "ends": time.time() + 86400,
    }


def weather(lat, rain=0.0, code=1):
    """Return a forecast that shows which place it is for."""
    start = int(time.time()) // 3600 * 3600
    hour = {
        "temperature_2m": lat, "precipitation_probability": 60, "precipitation": rain,
        "weather_code": code, "is_day": 1, "wind_speed_10m": 1, "wind_direction_10m": 1,
        "wind_gusts_10m": 1, "apparent_temperature": lat, "snowfall": 0,
    }
    return {
        "tz": "UTC", "current": {"lat": lat}, "past": [],
        "minutely": [{"time": start + i * 900, "precipitation": rain} for i in range(9)],
        "hourly": [{**hour, "time": start + i * 3600} for i in range(48)],
        "daily": [{
            "time": start // 86400 * 86400, "temperature_2m_max": 51.4,
            "temperature_2m_min": 30, "precipitation_probability_max": 20,
        }],
    }


class World:
    """What the services answer, and who asked."""

    def __init__(self):
        self.read, self.alerts, self.rain, self.code, self.down = [], {}, 0.0, 1, False

    async def forecast(self, session, lat, lon, metric):
        self.read.append((lat, lon))
        if self.down:
            raise TimeoutError
        return weather(lat, self.rain, self.code)

    async def alert(self, session, lat, lon):
        return self.alerts.get(round(lat), [])


def place(hass, who, spot, user=None, state="not_home"):
    """Put somebody somewhere."""
    where = {"latitude": spot[0], "longitude": spot[1]} if spot else {}
    hass.states.async_set(f"person.{who}", state, {**where, "user_id": user})


@pytest.fixture
async def world(hass, enable_custom_integrations, hass_admin_user, hass_read_only_user):
    """Set the app up with one person at home and one away."""
    assert await async_setup_component(hass, "http", {})
    found = World()
    place(hass, "ann", NORFOLK, hass_admin_user.id, "home")
    place(hass, "bob", RICHMOND, hass_read_only_user.id)
    with (
        patch.object(services, "forecast", found.forecast),
        patch.object(services, "alerts", found.alert),
        patch.object(services, "snow_address", AsyncMock(return_value=None)),
        patch.object(services, "radar_run", AsyncMock(side_effect=TimeoutError)),
        patch.object(people, "phones", lambda hass, person: [f"notify.{person.object_id}"]),
        patch("homeassistant.components.panel_custom.async_register_panel"),
        patch("homeassistant.components.frontend.async_remove_panel"),
    ):
        entry = MockConfigEntry(
            domain="weather_pro",
            data={"name": "Home", "latitude": NORFOLK[0], "longitude": NORFOLK[1]},
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        found.coordinator = entry.runtime_data
        yield found


async def refresh(hass, world, forecasts=True):
    """Read everything again."""
    if forecasts:
        for reading in world.coordinator._readings:
            reading.forecast_at = 0
    await world.coordinator.async_refresh()
    await hass.async_block_till_done()


async def test_each_user_sees_their_own_place(
    hass, world, hass_client, hass_read_only_access_token
):
    """The sign-in decides, and nobody else's place is in the answer."""
    ann = await (await (await hass_client()).get("/api/weather_pro/data")).json()
    assert ann["place"]["name"] == "Home"
    assert ann["place"]["home"] is True
    client = await hass_client(hass_read_only_access_token)
    bob = await (await client.get("/api/weather_pro/data")).json()
    assert bob["place"]["name"] == "Near Richmond"
    assert bob["place"]["home"] is False
    assert bob["current"]["lat"] == RICHMOND[0]


async def test_close_together_costs_one_forecast(hass, world):
    """Reads are shared, and places nobody is at are let go."""
    assert world.read == [NORFOLK, RICHMOND]
    place(hass, "bob", (37.55, -77.45))
    await hass.async_block_till_done()
    await refresh(hass, world, forecasts=False)
    assert len(world.read) == 2
    place(hass, "bob", (39.29, -76.61))
    await hass.async_block_till_done()
    assert len(world.read) == 3
    assert world.coordinator._people["person.bob"]["place"]["name"] == "Near Baltimore"


async def test_alerts_go_to_who_is_there(hass, world):
    """Also when somebody drives into one, and only once."""
    told = async_capture_events(hass, "weather_pro_notice")
    home = async_capture_events(hass, "weather_pro_new_alert")
    world.alerts = {38: [alert("r")], 39: [alert("b", "Minor")]}
    await refresh(hass, world)
    await refresh(hass, world)
    assert [(e.data["person"], e.data["tag"], e.data["level"]) for e in told] == [
        ("person.bob", "r", 2)
    ]
    assert told[0].data["phones"] == ["notify.bob"]
    assert told[0].data["message"] == "Warning r"
    assert not home
    place(hass, "bob", (39.29, -76.61))
    await hass.async_block_till_done()
    await refresh(hass, world)
    place(hass, "bob", RICHMOND)
    await hass.async_block_till_done()
    await refresh(hass, world)
    assert [e.data["tag"] for e in told] == ["r", "b"]
    assert told[1].data["level"] == 1


async def test_rain_and_storms_are_told_when_they_change(hass, world):
    """Once when it starts and once when it is dry again."""
    told = async_capture_events(hass, "weather_pro_notice")
    world.rain, world.code = 1.0, 95
    await refresh(hass, world)
    await refresh(hass, world)
    bob = [e.data["kind"] for e in told if e.data["person"] == "person.bob"]
    assert bob == ["storm", "rain_start"]
    world.rain, world.code = 0.0, 1
    await refresh(hass, world)
    assert told[-1].data["kind"] == "rain_stop"


async def test_worse_driving_is_told(hass, world):
    """For the vehicles of that person, and not again right away."""
    told = async_capture_events(hass, "weather_pro_notice")
    bike = [{"id": "1", "name": "Bike", "kind": "motorcycle"}]
    with patch(
        "custom_components.weather_pro.coordinator.vehicles_for",
        lambda hass, entry, user: bike if user == hass.states.get("person.bob").attributes["user_id"] else [],
    ):
        await refresh(hass, world)
        for rain in (1.0, 0.0, 1.0):
            world.rain = rain
            await refresh(hass, world)
    driving = [e.data for e in told if e.data["kind"] == "driving"]
    assert [d["person"] for d in driving] == ["person.bob"]
    assert driving[0]["level"] == 2
    assert driving[0]["title"] == "Bike: leave it parked"
    assert driving[0]["url"] == "/weather-pro/driving"


async def test_an_old_place_says_so(hass, world, freezer):
    """Alerts still go out with the age, but no advice for a place they left."""
    told = async_capture_events(hass, "weather_pro_notice")
    freezer.tick(5 * 3600)
    world.rain = 1.0
    world.alerts = {38: [alert("r")]}
    await refresh(hass, world)
    bob = [e.data for e in told if e.data["person"] == "person.bob"]
    assert [d["kind"] for d in bob] == ["alert"]
    assert bob[0]["place"] == "Near Richmond, where your phone was 5 hours ago"


async def test_a_restart_does_not_make_a_place_new(hass, world, freezer):
    """Home Assistant puts the old place back as if it was just told."""
    old = world.coordinator._people["person.bob"]["place"]["seen"]
    kept = dict(world.coordinator._places_seen)
    freezer.tick(7200)
    hass.states.async_remove("person.bob")
    place(hass, "bob", RICHMOND)
    world.coordinator._restored.clear()
    world.coordinator._places_seen = kept
    await refresh(hass, world)
    assert world.coordinator._people["person.bob"]["place"]["seen"] == old
    freezer.tick(60)
    place(hass, "bob", (37.541, -77.44))
    await refresh(hass, world)
    assert world.coordinator._people["person.bob"]["place"]["seen"] == time.time()


async def test_no_place_and_no_service(hass, world):
    """Home is shown, but no news is sent on a guess. A failure keeps the last place."""
    told = async_capture_events(hass, "weather_pro_notice")
    place(hass, "bob", None, state="unknown")
    world.alerts = {37: [alert("h")]}
    await refresh(hass, world)
    assert [e.data["person"] for e in told] == ["person.ann"]
    place(hass, "bob", RICHMOND)
    await refresh(hass, world)
    world.down = True
    place(hass, "bob", (45.0, -110.0))
    await refresh(hass, world)
    assert world.coordinator._people["person.bob"]["place"]["name"] == "Near Richmond"


async def test_briefing(hass, world, hass_read_only_user):
    """The action returns what an automation needs for each person."""
    answer = await hass.services.async_call(
        "weather_pro", "briefing", blocking=True, return_response=True
    )
    ann, bob = answer["people"]
    assert (ann["place"], bob["place"]) == ("Home", "Near Richmond")
    assert bob["phones"] == ["notify.bob"]
    assert bob["message"] == "High 51°, low 30°, 20% chance of rain or snow."
    assert bob["umbrella"] is True
    assert ann["freeze"] is False
    answer = await hass.services.async_call(
        "weather_pro", "briefing", blocking=True, return_response=True,
        context=Context(user_id=hass_read_only_user.id),
    )
    assert [one["person"] for one in answer["people"]] == ["person.bob"]


async def test_phones(hass, enable_custom_integrations):
    """A phone is found through the tracker of a person."""
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    entry = MockConfigEntry(domain="mobile_app")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("mobile_app", "x")}
    )
    tracker = er.async_get(hass).async_get_or_create(
        "device_tracker", "mobile_app", "x", device_id=device.id
    )
    hass.states.async_set(
        "person.bob", "home", {"device_trackers": [tracker.entity_id, "device_tracker.gone"]}
    )
    bob = hass.states.get("person.bob")
    assert people.phones(hass, bob) == []
    hass.config.components.add("mobile_app")
    assert people.phones(hass, bob) == []
    with (
        patch("homeassistant.components.mobile_app.util.webhook_id_from_device_id", return_value="w"),
        patch("homeassistant.components.mobile_app.util.get_notify_service", return_value="mobile_app_x"),
    ):
        assert people.phones(hass, bob) == ["notify.mobile_app_x"]


def test_words():
    """Lengths of time read well."""
    assert [notices.ago(s) for s in (10, 3000, 7200, 200000)] == [
        "1 min ago", "50 min ago", "2 hours ago", "2 days ago",
    ]


async def test_everybody_keeps_their_own_commute(
    hass, world, hass_client, hass_client_no_auth, hass_admin_user, hass_read_only_access_token
):
    """The other end gets its own weather, and nobody sees somebody else's commute."""
    hass.states.async_set("zone.work", "0", {"latitude": 38.9, "longitude": -77.0, "friendly_name": "Work"})
    mine = await hass_client()
    theirs = await hass_client(hass_read_only_access_token)
    url = "/api/weather_pro/commute"

    async def shown(client):
        return (await (await client.get("/api/weather_pro/data")).json())["commute"]

    now = time.gmtime()
    good = {
        "days": [0, 1, 2, 3, 4, 5, 6], "leave": f"{(now.tm_hour + 2) % 24:02}:00",
        "back": f"{(now.tm_hour + 5) % 24:02}:00", "minutes": 30, "place": "zone.work",
    }
    before = await shown(mine)
    assert (before["mine"], before["plan"]) == (None, None)
    assert before["places"][0] == {"id": "zone.work", "name": "Work"}
    assert any(p["name"] == "Norfolk" for p in before["places"])
    assert (await mine.post(url, json=good)).status == 200
    assert (38.9, -77.0) in world.read
    found = await shown(mine)
    assert (found["mine"], found["place"]) == (good, "Work")
    assert found["plan"]["trips"][0]["way"] == "out"
    assert (await shown(theirs))["mine"] is None

    for wrong in (
        {**good, "days": []}, {**good, "days": [7]}, {**good, "leave": "7:30"},
        {**good, "back": "25:00"}, {**good, "minutes": 0}, {**good, "place": "zone.nowhere"}, [],
    ):
        assert (await mine.post(url, json=wrong)).status == 400
    assert (await (await hass_client_no_auth()).post(url, json=good)).status == 401

    hass.states.async_remove("zone.work")  # still theirs to keep
    assert (await shown(mine))["mine"]["place"] == "zone.work"
    again = Commutes(hass)  # after a restart
    await again.async_load()
    assert again.of(hass_admin_user.id)["place"]["name"] == "Work"
    assert (await theirs.delete(url)).status == 200
    assert (await shown(mine))["mine"] == good
    assert (await mine.delete(url)).status == 200
    assert (await shown(mine))["mine"] is None


def test_the_briefing_names_the_commute():
    plan = {"today": True, "title": "Take Truck", "why": "Rain", "trips": [{"extra": 10}, {"extra": 0}]}
    data = {**weather(50), "metric": False}
    assert notices.briefing(data, plan)["message"].endswith("Commute: Take Truck. Rain. Allow 10 more minutes.")
    assert "Commute" not in notices.briefing(data, {**plan, "today": False})["message"]
