"""The notifications people get with the automations that come along."""

from pathlib import Path
import shutil

import pytest
from pytest_homeassistant_custom_component.common import async_mock_service

from homeassistant.core import SupportsResponse
from homeassistant.setup import async_setup_component

ROOT = Path(__file__).parents[1] / "blueprints/automation/weather_pro"
NOTICE = {
    "kind": "alert", "title": "Tornado Warning", "message": "Take cover", "level": 2,
    "url": "/weather-pro/alert/x", "official_url": "https://www.weather.gov", "tag": "x",
    "person": "person.bob", "phones": ["notify.bob"], "place": "Near Richmond",
}


@pytest.fixture
async def automation(hass, tmp_path):
    """Return a function that makes an automation of a blueprint."""
    hass.config.config_dir = str(tmp_path)
    shutil.copytree(ROOT, tmp_path / "blueprints/automation/weather_pro")

    async def make(name, **inputs):
        assert await async_setup_component(hass, "automation", {"automation": {
            "alias": "t", "use_blueprint": {"path": f"weather_pro/{name}.yaml", "input": inputs},
        }})
        await hass.async_block_till_done()
        assert hass.states.get("automation.t").state == "on"

    return make


async def fire(hass, **changes):
    """Send one notice."""
    hass.bus.async_fire("weather_pro_notice", {**NOTICE, **changes})
    await hass.async_block_till_done()


async def test_notices(hass, automation, freezer):
    """Loud only for the worst alerts, quiet at night, and only to who was picked."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to("2026-12-29 12:00:00")
    sent = async_mock_service(hass, "notify", "bob")
    await automation("notices", people=["person.bob"], kinds=["alert", "driving"])
    await fire(hass)
    data = sent[0].data
    assert data["message"] == "Take cover\nNear Richmond"
    assert data["data"]["push"]["interruption-level"] == "critical"
    assert data["data"]["push"]["sound"]["critical"] == 1
    assert data["data"]["actions"][0]["uri"] == "https://www.weather.gov"
    await fire(hass, level=1)
    assert sent[1].data["data"]["push"]["interruption-level"] == "active"
    assert sent[1].data["data"]["push"]["sound"]["critical"] == 0
    await fire(hass, person="person.ann")
    await fire(hass, kind="storm")
    assert len(sent) == 2
    await fire(hass, kind="driving", level=2)
    assert sent[2].data["data"]["push"]["sound"]["critical"] == 0
    freezer.move_to("2026-12-29 23:30:00")
    await fire(hass, kind="driving")
    assert len(sent) == 3
    await fire(hass)
    assert len(sent) == 4


@pytest.mark.parametrize(("only", "count"), [(False, 2), (True, 1)])
async def test_briefing(hass, automation, only, count):
    """Everybody gets their own, and an umbrella only where it rains."""
    one = {"person": "person.a", "place": "Home", "message": "High 51°", "url": "/weather-pro",
           "umbrella": True, "chance_2h": 60, "chance_4h": 70, "phones": ["notify.a"]}
    two = {**one, "person": "person.b", "umbrella": False, "phones": ["notify.b"]}

    async def answer(call):
        return {"people": [one, two]}

    hass.services.async_register(
        "weather_pro", "briefing", answer, supports_response=SupportsResponse.ONLY
    )
    a, b = async_mock_service(hass, "notify", "a"), async_mock_service(hass, "notify", "b")
    await automation("briefing", only_umbrella=only)
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.t"}, blocking=True)
    await hass.async_block_till_done()
    assert len(a) + len(b) == count
    expected = "Rain chance is 60% in the next 2 hours, 70% in the next 4." if only else "High 51°"
    assert a[0].data["message"] == expected
    await hass.services.async_call("automation", "turn_off", {"entity_id": "automation.t"}, blocking=True)
