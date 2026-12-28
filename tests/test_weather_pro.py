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
