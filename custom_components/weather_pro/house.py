"""Knows which windows stand open, to say so before it rains in."""

import time
from typing import Any

from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

# What counts by itself. Doors open and close all day, so those have to be picked.
WATCHED = {
    "binary_sensor": {"window", "garage_door"},
    "cover": {"window", "garage"},
}
SOON_SECONDS = 1800
WET_INCHES = 0.004
WET_MM = 0.1


def find(hass: HomeAssistant) -> list[str]:
    """Find the window and garage sensors of the house."""
    registry = er.async_get(hass)
    found = []
    for state in hass.states.async_all(list(WATCHED)):
        entry = registry.async_get(state.entity_id)
        # The registry knows the kind also when somebody changed it.
        kind = (entry and entry.device_class) or state.attributes.get("device_class")
        if kind in WATCHED[state.domain] and not (entry and entry.hidden_by):
            found.append(state.entity_id)
    return sorted(found)


def wet_in(steps: list[dict[str, Any]], metric: bool) -> int | None:
    """Return the minutes until it gets wet, 0 when it is, None when not soon."""
    now = time.time()
    for step in steps:
        if step["time"] + 900 <= now:
            continue
        if step["time"] - now > SOON_SECONDS:
            return None
        if (step["precipitation"] or 0) >= (WET_MM if metric else WET_INCHES):
            return max(0, round((step["time"] - now) / 60))
    return None


def standing_open(hass: HomeAssistant, chosen: list[str] | None) -> dict[str, str]:
    """Return what is open now: entity to name. A lost sensor is not open."""
    names = {}
    for entity_id in find(hass) if chosen is None else chosen:
        state = hass.states.get(entity_id)
        if state and state.state in (STATE_ON, "open", "opening"):
            names[entity_id] = state.name
    return names
