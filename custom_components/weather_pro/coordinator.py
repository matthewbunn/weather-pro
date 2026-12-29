"""Keeps the newest weather, so ten open screens cost no more than one."""

import asyncio
from collections import deque
from datetime import timedelta
import json
import logging
from pathlib import Path
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE, CONF_NAME
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.location import distance
from homeassistant.util.unit_system import METRIC_SYSTEM

from . import commute, driving, house, notices, outlook, people, sources
from .commutes import COMMUTES, places
from .const import (
    CONF_WATCHED,
    DOMAIN,
    EVENT_NEW_ALERT,
    EVENT_NOTICE,
    EVENT_OPEN_IN_RAIN,
    PANEL_PATH,
)
from .people import Spot
from .reading import FAILURES, Reading
from .vehicles import vehicles_for

_LOGGER = logging.getLogger(__name__)

HOME = "home"
ALERTS_EVERY = timedelta(minutes=2)
GRID_SECONDS = 1800
EXTRA_SECONDS = 900
RETRY_SECONDS = 120
# Open-Meteo gives 10,000 places a day and 600 a minute for free. The forecast comes first.
PLACES_A_DAY = 6000
PLACES_A_MINUTE = 500
KEPT_AREAS = 12
# People this close together, in meters, share a forecast. Alerts are read for the exact place.
SHARED = 5000
KEPT_READINGS_SECONDS = 3600
# The same bad news about driving is not told again within this time.
DRIVING_SECONDS = 3 * 3600
# Older weather gives no advice about the commute.
OLD_SECONDS = 3 * 3600

type WeatherProConfigEntry = ConfigEntry[WeatherProCoordinator]


class WeatherProCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Reads alerts every two minutes and the forecast every ten."""

    config_entry: WeatherProConfigEntry

    def __init__(self, hass: HomeAssistant, entry: WeatherProConfigEntry) -> None:
        """Remember the place."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=ALERTS_EVERY,
        )
        self._session = async_get_clientsession(hass)
        self._lat: float = entry.data[CONF_LATITUDE]
        self._lon: float = entry.data[CONF_LONGITUDE]
        self._metric = hass.config.units is METRIC_SYSTEM
        self._home = Spot(entry.data[CONF_NAME], self._lat, self._lon, True)
        self._readings = [Reading(self._lat, self._lon)]
        self._radar_run: int | None = None
        self._extra_at = 0.0
        # The weather of each person, by entity.
        self._people: dict[str, dict[str, Any]] = {}
        self._spots: dict[str, Spot] = {}
        self._before: dict[str, dict[str, Any]] = {}
        self._drive_told: dict[str, float] = {}
        self._told_open: set[str] = set()
        # The last alerts that were read for each place.
        self._alerts: dict[tuple[float, float], list[dict[str, Any]]] = {}
        # What the map's layers were read for: the area, when, and the answer.
        self._areas: deque[tuple[sources.Area, float, dict[str, Any]]] = deque(
            maxlen=KEPT_AREAS
        )
        self._home_tried = 0.0
        self._places: deque[tuple[float, int]] = deque()
        self._cities: list[list] = []
        self._grid_lock = asyncio.Lock()
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.people")
        self._old_store: Store[list[str]] = Store(hass, 1, f"{DOMAIN}.seen_alerts")
        # Which alerts were told, to each person and for the home. Somebody who is not
        # here yet gets no news: what is active then is old.
        self._seen: dict[str, list[str]] = {}
        # Where each phone was and when it said so. After a restart Home Assistant
        # remembers the place, but not how old it is.
        self._places_seen: dict[str, list[float]] = {}
        self._restored: dict[str, float] = {}

    async def async_load(self) -> None:
        """Remember which alerts were told, also across a restart."""
        self._cities = await self.hass.async_add_executor_job(_load_cities)
        if kept := await self._store.async_load():
            self._seen = kept["seen"]
            self._places_seen = kept["places"]
        elif (old := await self._old_store.async_load()) is not None:
            # From before each person had their own.
            everybody = [state.entity_id for state in people.persons(self.hass)]
            self._seen = {who: list(old) for who in (HOME, *everybody)}

    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {"seen": self._seen, "places": self._places_seen}, 10
        )

    def _find_people(self) -> dict[str, Spot]:
        """Return where everybody is."""
        found = {}
        for person in people.persons(self.hass):
            who = person.entity_id
            place = people.where(self.hass, person)
            if place:
                lat, lon, told = place
                kept = self._places_seen.get(who)
                if who not in self._restored:
                    same = kept is not None and kept[:2] == [lat, lon]
                    self._restored[who] = told if same else 0
                if kept and self._restored[who] == told:
                    told = kept[2]
                if [lat, lon, told] != kept:
                    self._places_seen[who] = [lat, lon, told]
                    self._save()
                place = lat, lon, told
            found[who] = people.spot_of(person, place, self._home, self._cities)
        return found

    @callback
    def async_person_changed(self, event: Event[EventStateChangedData]) -> None:
        """Read the weather anew for somebody who went somewhere."""
        person = event.data["new_state"]
        old = person and self._spots.get(person.entity_id)
        found = person and people.where(self.hass, person)
        if not old or not found:
            return
        if (distance(found[0], found[1], old.lat, old.lon) or 0) > people.AT_HOME:
            self.hass.async_create_task(self.async_request_refresh())

    def _nearest(self, spot: Spot) -> tuple[float, Reading]:
        """Return the closest place with a forecast, and how many meters away it is."""
        near = [(distance(spot.lat, spot.lon, r.lat, r.lon) or 0, r) for r in self._readings]
        return min(near, key=lambda one: one[0])

    def _reading(self, spot: Spot, now: float) -> Reading:
        """Return the forecast to use for a place, a new one when nobody was near."""
        far, best = self._nearest(spot)
        if far > SHARED:
            best = Reading(spot.lat, spot.lon)
            self._readings.append(best)
        best.used = now
        return best

    async def _async_update_data(self) -> dict[str, Any]:
        """Read what is due, for home and for everybody. Old weather stays when a service is down."""
        now = time.time()
        home = self._readings[0]
        spots = self._spots = self._find_people()
        readings = {who: self._reading(spot, now) for who, spot in spots.items()}
        # The other end of each commute.
        ends = self.hass.data[COMMUTES].spots()
        for spot in ends:
            self._reading(spot, now)
        self._readings = [
            r for r in self._readings if r is home or now - r.used < KEPT_READINGS_SECONDS
        ]
        wanted = [r for r in self._readings if r is home or r.used == now]
        points = {_point(spot): spot for spot in (self._home, *spots.values(), *ends)}
        run, answers, *_ = await asyncio.gather(
            self._read_radar_run(now),
            asyncio.gather(*(self._read_alerts(spot) for spot in points.values())),
            *(r.refresh(self._session, self._metric, now) for r in wanted),
        )
        if run:
            self._radar_run = run
        if home.forecast is None:
            raise UpdateFailed("No forecast")
        alerts = dict(zip(points, answers, strict=True))
        self._alerts = {
            point: self._alerts.get(point, []) if found is None else found
            for point, found in alerts.items()
        }
        self._tell_open()
        data = self._data(self._home, home, alerts, self.data, now)
        self._tell_home(alerts[_point(self._home)])
        for who, spot in spots.items():
            reading = readings[who]
            if reading.forecast is None:
                # Just arrived, and the service is down: the last place, which says its name.
                self._people.setdefault(who, data)
                continue
            mine = self._data(spot, reading, alerts, self._people.get(who), now)
            self._people[who] = mine
            if spot.known and self.hass.is_running:
                self._tell_person(who, spot, mine, alerts[_point(spot)])
        for gone in self._people.keys() - spots.keys():
            del self._people[gone]
        return data

    async def _read_radar_run(self, now: float) -> int | None:
        if now - self._extra_at < EXTRA_SECONDS:
            return None
        self._extra_at = now
        try:
            return await sources.radar_run(self._session)
        except FAILURES as err:
            _LOGGER.debug("No radar run: %s", err)
            return None

    async def _read_alerts(self, spot: Spot) -> list[dict[str, Any]] | None:
        try:
            return await sources.alerts(self._session, spot.lat, spot.lon)
        except FAILURES as err:
            _LOGGER.debug("The alerts did not answer: %s", err)
            return None

    def _data(
        self,
        spot: Spot,
        reading: Reading,
        answers: dict[tuple[float, float], list[dict[str, Any]] | None],
        old: dict[str, Any] | None,
        now: float,
    ) -> dict[str, Any]:
        """Put together what the app shows for one place."""
        alerts = answers[_point(spot)]
        alerts_ok = alerts is not None
        if alerts is None:
            alerts = [
                a for a in (old or {}).get("alerts", []) if (a["ends"] or now) >= now
            ]
        return {
            "place": people.as_dict(spot),
            "metric": self._metric,
            "updated": int(reading.forecast_at),
            "alerts": alerts,
            "alerts_ok": alerts_ok,
            "snow": reading.snow,
            "radar_run": self._radar_run,
            **reading.forecast,
        }

    def for_user(self, user_id: str | None) -> dict[str, Any]:
        """Return the weather where this user is, or at home, with their vehicles."""
        who = people.person_of(self.hass, user_id)
        data = self._with_driving(self._people.get(who, self.data), user_id)
        now = time.time()
        if data["driving"]:
            vehicles = vehicles_for(self.hass, self.config_entry, user_id)
            hours = driving.road(data, data["metric"], now, None)
            times = outlook.Times(data["tz"], now)
            past = driving.temperatures(data["past"], data["metric"])
            data["driving"] |= {
                "week": outlook.week(hours, data["alerts"], vehicles, times),
                "tips": outlook.tips(hours, past, vehicles, data["metric"], times),
            }
        mine = self.hass.data[COMMUTES].of(user_id)
        data["commute"] = {
            "mine": mine and {**mine, "place": (mine["place"] or {}).get("id")},
            "place": mine and (mine["place"] or {}).get("name"),
            "plan": self._commute(user_id, now),
            "places": [
                {"id": p["id"], "name": p["name"]} for p in self.commute_places(user_id)
            ],
        }
        return data

    def commute_places(self, user_id: str | None) -> list[dict[str, Any]]:
        """Return where this user can commute to, also when a zone they use is gone."""
        found = places(self.hass, self._home, self._cities)
        mine = self.hass.data[COMMUTES].of(user_id)
        if mine and mine["place"] and all(p["id"] != mine["place"]["id"] for p in found):
            found.insert(0, mine["place"])
        return found

    def _commute(self, user_id: str | None, now: float) -> dict[str, Any] | None:
        """Return the advice for the next commute, or None without one or without weather."""
        mine = self.hass.data[COMMUTES].of(user_id)
        if not mine:
            return None
        spots = [self._home]
        if place := mine["place"]:
            spots.append(Spot(place["name"], place["lat"], place["lon"], False))
        ends = []
        for spot in spots:
            far, reading = self._nearest(spot)
            if far > SHARED or not reading.forecast or now - reading.forecast_at > OLD_SECONDS:
                return None
            alerts = self._alerts.get(_point(spot), [])
            ends.append(commute.end(reading.forecast, alerts, self._metric, now))
        return commute.plan(
            mine,
            ends,
            [(spot.lat, spot.lon) for spot in spots],
            vehicles_for(self.hass, self.config_entry, user_id),
            self._readings[0].forecast["tz"],
            self._metric,
            now,
        )

    def _with_driving(self, data: dict[str, Any], user_id: str | None) -> dict[str, Any]:
        vehicles = vehicles_for(self.hass, self.config_entry, user_id)
        advice = driving.report(
            data, data["alerts"], vehicles, data["metric"], time.time()
        )
        return {**data, "driving": advice}

    def briefings(self) -> list[dict[str, Any]]:
        """Return the weather of each person in words, for notifications at a fixed time."""
        now = time.time()
        found = []
        for person in people.persons(self.hass):
            spot = self._spots.get(person.entity_id)
            data = self._people.get(person.entity_id)
            if not spot or not spot.known or not data or not data["daily"]:
                continue
            user_id = person.attributes.get("user_id")
            mine = self._with_driving(data, user_id)
            plan = self._commute(user_id, now)
            found.append(
                {
                    "person": person.entity_id,
                    "phones": people.phones(self.hass, person),
                    "place": notices.place_words(spot, now),
                    "home": spot.home,
                    "url": f"/{PANEL_PATH}",
                    **notices.briefing(mine, plan),
                }
            )
        return found

    def house(self) -> dict[str, Any] | None:
        """Return what stands open while it is wet or about to be, or None."""
        forecast = self._readings[0].forecast
        if not forecast:
            return None
        wet = house.wet_in(forecast["minutely"], self._metric)
        if wet is None:
            return None
        chosen = self.config_entry.options.get(CONF_WATCHED)
        names = house.standing_open(self.hass, chosen)
        return {"wet_in": wet, "open": names} if names else None

    def _tell_open(self) -> None:
        """Fire an event once for each thing left open, until it closes or dries up."""
        found = self.house()
        names = found["open"] if found else {}
        new = set(names) - self._told_open
        self._told_open = set(names)
        if new:
            self.hass.bus.async_fire(
                EVENT_OPEN_IN_RAIN,
                {
                    "wet_in": found["wet_in"],
                    "names": [names[one] for one in sorted(new)],
                    "entities": sorted(new),
                    "url": f"/{PANEL_PATH}",
                },
            )

    def _new_alerts(self, who: str, alerts: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        """Return what was not told yet. A new wording of an old alert is not new."""
        if alerts is None:
            return []
        first_time = who not in self._seen
        seen = self._seen.get(who, [])
        new = [
            a for a in alerts if a["id"] not in seen and not set(a["replaces"]) & set(seen)
        ]
        fresh = [a["id"] for a in alerts if a["id"] not in seen]
        if fresh or first_time:
            self._seen[who] = (seen + fresh)[-200:]
            self._save()
        return [] if first_time else new

    def _tell_home(self, alerts: list[dict[str, Any]] | None) -> None:
        """Fire an event for each new alert at home, wherever everybody is."""
        for alert in self._new_alerts(HOME, alerts):
            self.hass.bus.async_fire(
                EVENT_NEW_ALERT,
                {
                    "id": alert["id"],
                    "event": alert["event"],
                    "severity": alert["severity"],
                    "headline": alert["headline"],
                    "url": f"/{PANEL_PATH}/alert/{alert['id']}",
                    "official_url": alert["url"],
                },
            )

    def _tell_person(
        self, who: str, spot: Spot, data: dict[str, Any], alerts: list[dict[str, Any]] | None
    ) -> None:
        """Fire an event for each thing this person should know about where they are."""
        now = time.time()
        person = self.hass.states.get(who)
        found = [
            {
                "kind": "alert",
                "title": alert["event"],
                "message": alert["headline"] or alert["event"],
                "level": 2 if alert["severity"] in ("Severe", "Extreme") else 1,
                "severity": alert["severity"],
                "url": f"/{PANEL_PATH}/alert/{alert['id']}",
                "official_url": alert["url"],
                "tag": alert["id"],
            }
            for alert in self._new_alerts(who, alerts)
        ]
        mine = self._with_driving(data, person.attributes.get("user_id"))
        before, after = self._before.get(who), notices.state(mine)
        self._before[who] = after
        # Only official alerts are worth sending to somebody who may be long gone.
        if before and not notices.is_old(spot, now):
            for notice in notices.changes(mine, before, after):
                if notice["kind"] == "driving":
                    if now - self._drive_told.get(who, 0) < DRIVING_SECONDS:
                        continue
                    self._drive_told[who] = now
                found.append(notice)
        for notice in found:
            self.hass.bus.async_fire(
                EVENT_NOTICE,
                {
                    "url": f"/{PANEL_PATH}/driving"
                    if notice["kind"] == "driving"
                    else f"/{PANEL_PATH}",
                    "tag": f"weather-pro-{notice['kind']}",
                    **notice,
                    "person": who,
                    "phones": people.phones(self.hass, person),
                    "place": notices.place_words(spot, now),
                    "home": spot.home,
                },
            )

    async def async_grid(self, view: sources.Box | None) -> dict[str, Any] | None:
        """Return wind and temperature for what the map shows, or for around the home.

        None when it can't be read now. Nothing is read when nobody looks.
        """
        async with self._grid_lock:
            home = sources.home_area(self._lat, self._lon, self._cities)
            if view is None or home.box.covers(view):
                view = home.box
                wanted = home
            else:
                wanted = sources.view_area(view, self._cities)
            # A wide area serves a closer look only while its points are near enough.
            fine = max(1, (view.north - view.south) / 4, wanted.step)
            kept = [
                (at, grid)
                for area, at, grid in self._areas
                if area.box.covers(view) and area.step <= fine
            ]
            at, grid = max(kept, key=lambda one: one[0], default=(0.0, None))
            now = time.time()
            if now - at < GRID_SECONDS:
                return grid
            if not self._may_read(wanted, home, now):
                return grid
            try:
                grid = await sources.grid(self._session, wanted, self._metric)
                self._areas.append((wanted, now, grid))
            except FAILURES as err:
                _LOGGER.debug("The map's weather did not answer: %s", err)
            return grid

    def _may_read(self, area: sources.Area, home: sources.Area, now: float) -> bool:
        """Keep the map from using up what the forecast needs, and count what it reads."""
        while self._places and now - self._places[0][0] > 86400:
            self._places.popleft()
        minute = sum(places for at, places in self._places if now - at < 60)
        if minute + area.cost > PLACES_A_MINUTE:
            return False
        if area is home:
            if now - self._home_tried < RETRY_SECONDS:
                return False
            self._home_tried = now
        elif sum(places for _, places in self._places) + area.cost > PLACES_A_DAY:
            return False
        self._places.append((now, area.cost))
        return True


def _point(spot: Spot) -> tuple[float, float]:
    """Places that round to the same point get the same alerts."""
    return round(spot.lat, 2), round(spot.lon, 2)


async def async_forget_people(hass: HomeAssistant) -> None:
    """Remove what was kept about everybody, when Weather Pro is removed."""
    for name in ("people", "seen_alerts"):
        await Store(hass, 1, f"{DOMAIN}.{name}").async_remove()


def _load_cities() -> list[list]:
    return json.loads((Path(__file__).parent / "cities.json").read_text("utf-8"))
