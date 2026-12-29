"""Remembers the commute of each user, and offers places to commute to."""

from datetime import time
from typing import Any

import voluptuous as vol

from homeassistant.const import ATTR_LATITUDE, ATTR_LONGITUDE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.location import distance

from .const import DOMAIN
from .people import Spot

NEAR = 150000  # meters
MOST_CITIES = 40


def _clock(value: Any) -> str:
    """Accept "07:30" and nothing else."""
    if not isinstance(value, str) or len(value) != 5:
        raise vol.Invalid("Not a time")
    time.fromisoformat(value)
    return value


COMMUTE = vol.Schema(
    {
        vol.Required("days"): vol.All(
            [vol.All(int, vol.Range(min=0, max=6))], vol.Length(min=1, max=7), vol.Unique()
        ),
        vol.Required("leave"): _clock,
        vol.Required("back"): _clock,
        vol.Required("minutes"): vol.All(int, vol.Range(min=5, max=180)),
        # The id of one of the places offered, or None for close to home.
        vol.Optional("place", default=None): vol.Any(None, str),
    }
)


def places(hass: HomeAssistant, home: Spot, cities: list[list]) -> list[dict[str, Any]]:
    """Return the zones of Home Assistant and the larger cities around home."""
    found = [
        {
            "id": state.entity_id,
            "name": state.name,
            "lat": state.attributes[ATTR_LATITUDE],
            "lon": state.attributes[ATTR_LONGITUDE],
        }
        for state in hass.states.async_all("zone")
        if state.entity_id != "zone.home" and ATTR_LATITUDE in state.attributes
    ]
    # The list of cities starts with the largest.
    near = [
        {"id": f"city:{name}:{lat}:{lon}", "name": name, "lat": lat, "lon": lon}
        for name, lat, lon, *_ in cities
        if abs(lat - home.lat) < 1.5 and (distance(lat, lon, home.lat, home.lon) or 0) <= NEAR
    ][:MOST_CITIES]
    return sorted(found, key=lambda p: p["name"]) + sorted(near, key=lambda p: p["name"])


class Commutes:
    """The commute of each user of Home Assistant."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Prepare the storage."""
        self._store: Store[dict[str, dict[str, Any]]] = Store(hass, 1, f"{DOMAIN}.commutes")
        self._users: dict[str, dict[str, Any]] = {}

    async def async_load(self) -> None:
        """Read what was saved."""
        self._users = await self._store.async_load() or {}

    def of(self, user_id: str | None) -> dict[str, Any] | None:
        """Return the commute of a user. Its `place` has a name and a location, or is None."""
        return self._users.get(user_id)

    def spots(self) -> list[Spot]:
        """Return where everybody commutes to."""
        return [
            Spot(place["name"], place["lat"], place["lon"], False)
            for commute in self._users.values()
            if (place := commute["place"])
        ]

    async def async_put(self, user_id: str, commute: dict[str, Any]) -> None:
        """Keep the commute of a user."""
        self._users[user_id] = commute
        await self._store.async_save(self._users)

    async def async_drop(self, user_id: str) -> None:
        """Forget the commute of a user."""
        if self._users.pop(user_id, None):
            await self._store.async_save(self._users)

    async def async_forget(self) -> None:
        """Remove everything, when Weather Pro is removed."""
        self._users = {}
        await self._store.async_remove()


COMMUTES: HassKey[Commutes] = HassKey(f"{DOMAIN}_commutes")
