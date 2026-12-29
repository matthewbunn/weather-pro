"""Keeps the newest weather, so ten open screens cost no more than one."""

import asyncio
from collections import deque
from datetime import timedelta
import json
import logging
from pathlib import Path
import time
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.unit_system import METRIC_SYSTEM

from . import house, sources
from .const import (
    CONF_WATCHED,
    DOMAIN,
    EVENT_NEW_ALERT,
    EVENT_OPEN_IN_RAIN,
    PANEL_PATH,
)

_LOGGER = logging.getLogger(__name__)

ALERTS_EVERY = timedelta(minutes=2)
FORECAST_SECONDS = 600
GRID_SECONDS = 1800
EXTRA_SECONDS = 900
RETRY_SECONDS = 120
# Open-Meteo gives 10,000 places a day and 600 a minute for free. The forecast comes first.
PLACES_A_DAY = 8000
PLACES_A_MINUTE = 500
KEPT_AREAS = 12
FAILURES = (aiohttp.ClientError, TimeoutError, KeyError, ValueError, TypeError)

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
        self._forecast: dict[str, Any] | None = None
        self._forecast_at = 0.0
        # Snow totals and forecast radar: the rest shows without them.
        self._extra: dict[str, Any] = {"snow": None, "radar_run": None}
        self._extra_at = 0.0
        self._snow_address: str | None = None
        self._told_open: set[str] = set()
        # What the map's layers were read for: the area, when, and the answer.
        self._areas: deque[tuple[sources.Area, float, dict[str, Any]]] = deque(
            maxlen=KEPT_AREAS
        )
        self._home_tried = 0.0
        self._places: deque[tuple[float, int]] = deque()
        self._cities: list[list] | None = None
        self._grid_lock = asyncio.Lock()
        self._store: Store[list[str]] = Store(hass, 1, f"{DOMAIN}.seen_alerts")
        # None until the first alerts were ever read: those are not news.
        self._seen: list[str] | None = None

    async def async_load_seen(self) -> None:
        """Remember which alerts were told, also across a restart."""
        self._seen = await self._store.async_load()

    async def _async_update_data(self) -> dict[str, Any]:
        """Read what is due. Old weather stays when a service is down."""
        old = self.data or {}
        now = time.time()
        if now - self._forecast_at >= FORECAST_SECONDS:
            try:
                self._forecast = await sources.forecast(
                    self._session, self._lat, self._lon, self._metric
                )
                self._forecast_at = now
            except FAILURES as err:
                if self._forecast is None:
                    raise UpdateFailed(f"No forecast: {err}") from err
                _LOGGER.debug("The forecast did not answer: %s", err)
        if now - self._extra_at >= EXTRA_SECONDS:
            self._extra_at = now
            await self._read_extra()
        self._tell_open()
        alerts_ok = True
        try:
            alerts = await sources.alerts(self._session, self._lat, self._lon)
            self._tell(alerts)
        except FAILURES as err:
            _LOGGER.debug("The alerts did not answer: %s", err)
            alerts_ok = False
            alerts = [a for a in old.get("alerts", []) if (a["ends"] or now) >= now]
        return {
            "place": {
                "name": self.config_entry.data[CONF_NAME],
                "lat": self._lat,
                "lon": self._lon,
            },
            "metric": self._metric,
            "updated": int(self._forecast_at),
            "alerts": alerts,
            "alerts_ok": alerts_ok,
            **self._extra,
            **self._forecast,
        }

    async def _read_extra(self) -> None:
        """Read what is nice to have, each on its own, and keep the old when one fails."""

        async def read_snow() -> dict[str, Any] | None:
            if self._snow_address is None:
                self._snow_address = await sources.snow_address(
                    self._session, self._lat, self._lon
                )
            if self._snow_address is None:
                return None
            return await sources.snow(self._session, self._snow_address, self._metric)

        answers = await asyncio.gather(
            read_snow(), sources.radar_run(self._session), return_exceptions=True
        )
        for name, answer in zip(("snow", "radar_run"), answers, strict=True):
            if isinstance(answer, FAILURES):
                _LOGGER.debug("No %s: %s", name, answer)
            elif isinstance(answer, BaseException):
                raise answer
            else:
                self._extra[name] = answer

    def house(self) -> dict[str, Any] | None:
        """Return what stands open while it is wet or about to be, or None."""
        if not self._forecast:
            return None
        wet = house.wet_in(self._forecast["minutely"], self._metric)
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

    def _tell(self, alerts: list[dict[str, Any]]) -> None:
        """Fire an event for each new alert. A new wording of an old one is not new."""
        first_time = self._seen is None
        seen = self._seen or []
        new = [
            a for a in alerts if a["id"] not in seen and not set(a["replaces"]) & set(seen)
        ]
        fresh = [a["id"] for a in alerts if a["id"] not in seen]
        if not fresh and not first_time:
            return
        self._seen = (seen + fresh)[-200:]
        self._store.async_delay_save(lambda: self._seen, 1)
        if first_time:
            return
        for alert in new:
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

    async def async_grid(self, view: sources.Box | None) -> dict[str, Any] | None:
        """Return wind and temperature for what the map shows, or for around the home.

        None when it can't be read now. Nothing is read when nobody looks.
        """
        async with self._grid_lock:
            if self._cities is None:
                self._cities = await self.hass.async_add_executor_job(_load_cities)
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


def _load_cities() -> list[list]:
    return json.loads((Path(__file__).parent / "cities.json").read_text("utf-8"))
