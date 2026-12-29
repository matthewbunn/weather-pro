"""Knows who drives what."""

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant

from .const import CONF_KIND, CONF_PERSON, VEHICLE


def vehicles_for(
    hass: HomeAssistant, entry: ConfigEntry, user_id: str | None
) -> list[dict[str, Any]]:
    """Return the vehicles of a user, and those that belong to nobody in particular."""
    found = []
    for one in entry.subentries.values():
        if one.subentry_type != VEHICLE:
            continue
        if person := one.data.get(CONF_PERSON):
            state = hass.states.get(person)
            if not state or not user_id or state.attributes.get("user_id") != user_id:
                continue
        found.append(
            {"id": one.subentry_id, "name": one.data[CONF_NAME], "kind": one.data[CONF_KIND]}
        )
    return found
