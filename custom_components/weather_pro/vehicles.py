"""Knows who drives what. Everybody adds their own vehicles in the app."""

from typing import Any
from uuid import uuid4

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .driving import KINDS

MOST = 10  # vehicles for each user
VEHICLE = vol.Schema(
    {
        vol.Required("name"): vol.All(str, vol.Strip, vol.Length(min=1, max=40)),
        vol.Required("kind"): vol.In(KINDS),
    }
)


class Garage:
    """The vehicles of each user of Home Assistant."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Prepare the storage."""
        self._store: Store[dict[str, list[dict[str, Any]]]] = Store(
            hass, 1, f"{DOMAIN}.vehicles"
        )
        self._users: dict[str, list[dict[str, Any]]] = {}

    async def async_load(self) -> None:
        """Read what was saved."""
        self._users = await self._store.async_load() or {}

    def of(self, user_id: str | None) -> list[dict[str, Any]]:
        """Return the vehicles of a user."""
        return [dict(one) for one in self._users.get(user_id, [])]

    async def async_put(
        self, user_id: str, vehicle: dict[str, Any], vehicle_id: str | None = None
    ) -> bool:
        """Add a vehicle, or change the one with this id. False when that can't be."""
        mine = self.of(user_id)
        if vehicle_id is None:
            if len(mine) >= MOST:
                return False
            mine.append({"id": uuid4().hex, **vehicle})
        else:
            known = next((one for one in mine if one["id"] == vehicle_id), None)
            if known is None:
                return False
            known.update(vehicle)
        await self._async_save(user_id, mine)
        return True

    async def async_drop(self, user_id: str, vehicle_id: str) -> None:
        """Remove a vehicle."""
        mine = [one for one in self.of(user_id) if one["id"] != vehicle_id]
        await self._async_save(user_id, mine)

    async def _async_save(self, user_id: str, mine: list[dict[str, Any]]) -> None:
        self._users[user_id] = mine
        await self._store.async_save(self._users)

    async def async_forget(self) -> None:
        """Remove everything, when Weather Pro is removed."""
        self._users = {}
        await self._store.async_remove()


GARAGE: HassKey[Garage] = HassKey(f"{DOMAIN}_garage")


def vehicles_for(
    hass: HomeAssistant, entry: ConfigEntry, user_id: str | None
) -> list[dict[str, Any]]:
    """Return the vehicles of a user: `id`, `name` and `kind`."""
    return hass.data[GARAGE].of(user_id)
