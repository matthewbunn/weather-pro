"""Knows where each person is, from the phone they share their location with."""

from typing import Any, NamedTuple

from homeassistant.const import ATTR_LATITUDE, ATTR_LONGITUDE, STATE_HOME, STATE_NOT_HOME
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util.location import distance

# Closer to home than this is home: about a mile, in meters.
AT_HOME = 1600
NO_ZONE = {STATE_HOME, STATE_NOT_HOME, "unknown", "unavailable"}
CITY_DEGREES = 0.6


class Spot(NamedTuple):
    """A place to show the weather of."""

    name: str
    lat: float
    lon: float
    home: bool
    # When the phone last said where it is. None when that is not how the place is known.
    seen: float | None = None
    # False when nothing says where the person is, so home is only a guess.
    known: bool = True


def persons(hass: HomeAssistant) -> list[State]:
    """Return everybody Home Assistant knows."""
    return hass.states.async_all("person")


def person_of(hass: HomeAssistant, user_id: str | None) -> str | None:
    """Return the person who signs in as this user."""
    for state in persons(hass):
        if user_id and state.attributes.get("user_id") == user_id:
            return state.entity_id
    return None


def where(hass: HomeAssistant, person: State) -> tuple[float, float, float] | None:
    """Return the latitude, the longitude and when the phone told them."""
    lat = person.attributes.get(ATTR_LATITUDE)
    lon = person.attributes.get(ATTR_LONGITUDE)
    if lat is None or lon is None:
        return None
    source = hass.states.get(person.attributes.get("source") or "") or person
    return lat, lon, source.last_updated_timestamp


def nearest_city(cities: list[list], lat: float, lon: float) -> str | None:
    """Return the name of the closest city, or None in the middle of nowhere."""

    def far(city: list) -> float:
        # Good enough to compare places this close together.
        return max(abs(city[1] - lat), abs(city[2] - lon) * 0.8)

    near = [city for city in cities if far(city) <= CITY_DEGREES]
    if not near:
        return None
    best = min(near, key=lambda c: distance(lat, lon, c[1], c[2]) or 0)
    return best[0]


def spot_of(
    person: State, found: tuple[float, float, float] | None, home: Spot, cities: list[list]
) -> Spot:
    """Return the place to use for a person: where the phone is, or else home."""
    if found is None:
        return home._replace(known=person.state == STATE_HOME)
    lat, lon, seen = found
    if (distance(lat, lon, home.lat, home.lon) or 0) <= AT_HOME:
        return home._replace(seen=seen)
    if person.state not in NO_ZONE:
        name = person.state
    else:
        city = nearest_city(cities, lat, lon)
        name = f"Near {city}" if city else "Where you are"
    return Spot(name, lat, lon, False, seen)


def phones(hass: HomeAssistant, person: State) -> list[str]:
    """Return the actions that send a notification to the phones of a person."""
    if "mobile_app" not in hass.config.components:
        return []
    from homeassistant.components.mobile_app import util  # noqa: PLC0415

    registry = er.async_get(hass)
    found: list[str] = []
    for tracker in person.attributes.get("device_trackers") or []:
        entry = registry.async_get(tracker)
        if not entry or entry.platform != "mobile_app" or not entry.device_id:
            continue
        try:
            webhook = util.webhook_id_from_device_id(hass, entry.device_id)
            service = webhook and util.get_notify_service(hass, webhook)
        except KeyError:  # The phones are not ready yet.
            continue
        if service:
            found.append(f"notify.{service}")
    return found


def as_dict(spot: Spot) -> dict[str, Any]:
    """Return what the app shows of a place."""
    return {
        "name": spot.name,
        "lat": spot.lat,
        "lon": spot.lon,
        "home": spot.home,
        "seen": spot.seen,
    }
