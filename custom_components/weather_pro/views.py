"""The addresses of the app.

The app's own files are open to anybody who can reach Home Assistant, like its
sign-in page: they hold nothing private. The weather names where somebody is, so
that needs a sign-in, and everybody gets only their own.
"""

import hashlib
from pathlib import Path

from aiohttp import web
import voluptuous as vol

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.core import HomeAssistant

from .commutes import COMMUTE, COMMUTES
from .const import APP_PATH, DOMAIN
from .coordinator import WeatherProCoordinator
from .sources import Box
from .vehicles import GARAGE, VEHICLE

TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".png": "image/png",
    ".webmanifest": "application/manifest+json",
}


def load_app_files(version: str) -> dict[str, tuple[bytes, str, str]]:
    """Read the app into memory: name to content, type and fingerprint."""
    files = {}
    for path in (Path(__file__).parent / "frontend").iterdir():
        if path.suffix not in TYPES:
            continue
        body = path.read_bytes()
        if path.name == "sw.js":
            body = body.replace(b"__VERSION__", version.encode())
        mark = hashlib.sha256(body).hexdigest()[:16]
        files[path.name] = (body, TYPES[path.suffix], mark)
    return files


class AppView(HomeAssistantView):
    """Hands out the app's files."""

    url = APP_PATH + "/{name:.*}"
    extra_urls = [APP_PATH]
    name = "weather_pro:app"
    requires_auth = False

    def __init__(self, files: dict[str, tuple[bytes, str, str]]) -> None:
        """Keep the files."""
        self._files = files

    async def get(self, request: web.Request, name: str | None = None) -> web.Response:
        """Return one file, or nothing when the browser has it already."""
        if name is None:
            raise web.HTTPFound(APP_PATH + "/")
        found = self._files.get(name or "index.html")
        if found is None:
            raise web.HTTPNotFound
        body, content_type, mark = found
        # no-cache means "ask first", so an update shows at once.
        headers = {"Cache-Control": "no-cache", "ETag": f'"{mark}"'}
        if any(tag.value == mark for tag in request.if_none_match or ()):
            return web.Response(status=304, headers=headers)
        charset = None if content_type == "image/png" else "utf-8"
        return web.Response(
            body=body, content_type=content_type, charset=charset, headers=headers
        )


def _coordinator(hass: HomeAssistant) -> WeatherProCoordinator:
    entry = next(iter(hass.config_entries.async_loaded_entries(DOMAIN)), None)
    if entry is None:
        raise web.HTTPServiceUnavailable
    return entry.runtime_data


class DataView(HomeAssistantView):
    """The weather and the alerts."""

    url = "/api/weather_pro/data"
    name = "api:weather_pro:data"

    async def get(self, request: web.Request) -> web.Response:
        """Return the newest that is known, for where the signed-in user is."""
        hass = request.app[KEY_HASS]
        coordinator = _coordinator(hass)
        # A window may have been closed since the last refresh.
        found = coordinator.house()
        house = found and {**found, "open": list(found["open"].values())}
        data = coordinator.for_user(request["hass_user"].id)
        # The app has no use for the hours that are over.
        shown = {name: value for name, value in data.items() if name != "past"}
        return self.json({**shown, "house": house})


class VehiclesView(HomeAssistantView):
    """Lets everybody keep their own vehicles, also without being an administrator."""

    url = "/api/weather_pro/vehicles"
    extra_urls = ["/api/weather_pro/vehicles/{vehicle_id}"]
    name = "api:weather_pro:vehicles"

    async def post(
        self, request: web.Request, vehicle_id: str | None = None
    ) -> web.Response:
        """Add a vehicle, or change one of your own."""
        try:
            vehicle = VEHICLE(await request.json())
        except (ValueError, vol.Invalid):
            raise web.HTTPBadRequest from None
        garage = request.app[KEY_HASS].data[GARAGE]
        user = request["hass_user"].id
        if not await garage.async_put(user, vehicle, vehicle_id):
            return self.json_message("Too many vehicles, or this one is gone", 409)
        return self.json({"vehicles": garage.of(user)})

    async def delete(
        self, request: web.Request, vehicle_id: str | None = None
    ) -> web.Response:
        """Remove one of your own vehicles."""
        if vehicle_id is None:
            raise web.HTTPBadRequest
        garage = request.app[KEY_HASS].data[GARAGE]
        user = request["hass_user"].id
        await garage.async_drop(user, vehicle_id)
        return self.json({"vehicles": garage.of(user)})


class CommuteView(HomeAssistantView):
    """Lets everybody keep their own commute."""

    url = "/api/weather_pro/commute"
    name = "api:weather_pro:commute"

    async def post(self, request: web.Request) -> web.Response:
        """Keep your commute, and read the weather at the other end."""
        try:
            commute = COMMUTE(await request.json())
        except (ValueError, vol.Invalid):
            raise web.HTTPBadRequest from None
        hass = request.app[KEY_HASS]
        coordinator = _coordinator(hass)
        user = request["hass_user"].id
        if commute["place"] is not None:
            offered = coordinator.commute_places(user)
            place = next((p for p in offered if p["id"] == commute["place"]), None)
            if place is None:
                raise web.HTTPBadRequest
            commute["place"] = place
        await hass.data[COMMUTES].async_put(user, commute)
        if commute["place"]:
            await coordinator.async_refresh()
        return self.json({"commute": commute})

    async def delete(self, request: web.Request) -> web.Response:
        """Forget your commute."""
        await request.app[KEY_HASS].data[COMMUTES].async_drop(request["hass_user"].id)
        return self.json({"commute": None})


class GridView(HomeAssistantView):
    """Wind, temperature and cities for the map."""

    url = "/api/weather_pro/grid"
    name = "api:weather_pro:grid"

    async def get(self, request: web.Request) -> web.Response:
        """Return the layers, or say that there are none now."""
        view = None
        if request.query:
            try:
                view = Box(*(float(request.query[side]) for side in Box._fields))
            except (KeyError, ValueError):
                raise web.HTTPBadRequest from None
            # Written so that "nan" fails too.
            if not (
                -90 <= view.south < view.north <= 90
                and -180 <= view.west < view.east <= 180
            ):
                raise web.HTTPBadRequest
        grid = await _coordinator(request.app[KEY_HASS]).async_grid(view)
        if grid is None:
            return self.json_message("The map's weather is not available now", 503)
        return self.json(grid)
