"""The forecast of one place, and when it was read."""

import asyncio
import logging
from typing import Any

import aiohttp

from . import sources

_LOGGER = logging.getLogger(__name__)

FORECAST_SECONDS = 600
SNOW_SECONDS = 900
FAILURES = (aiohttp.ClientError, TimeoutError, KeyError, ValueError, TypeError)


class Reading:
    """Reads the forecast every ten minutes, and keeps the old one when that fails."""

    def __init__(self, lat: float, lon: float) -> None:
        """Remember the place."""
        self.lat = lat
        self.lon = lon
        self.used = 0.0
        self.forecast: dict[str, Any] | None = None
        self.forecast_at = 0.0
        # Snow totals: the rest shows without them.
        self.snow: dict[str, Any] | None = None
        self._snow_at = 0.0
        self._snow_address: str | None = None

    async def refresh(
        self, session: aiohttp.ClientSession, metric: bool, now: float
    ) -> None:
        """Read what is due."""
        await asyncio.gather(
            self._read_forecast(session, metric, now), self._read_snow(session, metric, now)
        )

    async def _read_forecast(
        self, session: aiohttp.ClientSession, metric: bool, now: float
    ) -> None:
        if now - self.forecast_at < FORECAST_SECONDS:
            return
        try:
            self.forecast = await sources.forecast(session, self.lat, self.lon, metric)
            self.forecast_at = now
        except FAILURES as err:
            _LOGGER.debug("The forecast did not answer: %s", err)

    async def _read_snow(
        self, session: aiohttp.ClientSession, metric: bool, now: float
    ) -> None:
        if now - self._snow_at < SNOW_SECONDS:
            return
        self._snow_at = now
        try:
            if self._snow_address is None:
                self._snow_address = await sources.snow_address(session, self.lat, self.lon)
            if self._snow_address is not None:
                self.snow = await sources.snow(session, self._snow_address, metric)
        except FAILURES as err:
            _LOGGER.debug("No snow totals: %s", err)
