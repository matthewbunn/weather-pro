"""Keeps the newest weather, so ten open screens cost no more than one."""

import asyncio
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

from . import sources
from .const import DOMAIN, EVENT_NEW_ALERT, PANEL_PATH

_LOGGER = logging.getLogger(__name__)

ALERTS_EVERY = timedelta(minutes=2)
FORECAST_SECONDS = 600
GRID_SECONDS = 1800
RETRY_SECONDS = 120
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
        self._grid: dict[str, Any] | None = None
        self._grid_at = 0.0
        self._grid_tried = 0.0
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
            **self._forecast,
        }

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

    async def async_grid(self) -> dict[str, Any] | None:
        """Return the map's wind and temperature, read only when somebody looks."""
        async with self._grid_lock:
            now = time.time()
            stale = now - self._grid_at >= GRID_SECONDS
            if stale and now - self._grid_tried >= RETRY_SECONDS:
                self._grid_tried = now
                try:
                    cities = await self.hass.async_add_executor_job(_load_cities)
                    self._grid = await sources.grid(
                        self._session, self._lat, self._lon, self._metric, cities
                    )
                    self._grid_at = now
                except FAILURES as err:
                    _LOGGER.debug("The map's weather did not answer: %s", err)
            return self._grid


def _load_cities() -> list[list]:
    return json.loads((Path(__file__).parent / "cities.json").read_text("utf-8"))
