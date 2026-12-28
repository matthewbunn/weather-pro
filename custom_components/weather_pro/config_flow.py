"""The form: what the place is called, and where it is."""

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_LATITUDE, CONF_LOCATION, CONF_LONGITUDE, CONF_NAME
from homeassistant.helpers.selector import LocationSelector, TextSelector

from .const import DOMAIN


class WeatherProConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up, or later move, the one place the app shows."""

    def _form(self, step: str, name: str, lat: float, lon: float) -> ConfigFlowResult:
        place = {CONF_LATITUDE: lat, CONF_LONGITUDE: lon}
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME, default=name): TextSelector(),
                    vol.Required(CONF_LOCATION, default=place): LocationSelector(),
                }
            ),
        )

    @staticmethod
    def _data(user_input: dict[str, Any]) -> dict[str, Any]:
        place = user_input[CONF_LOCATION]
        return {
            CONF_NAME: user_input[CONF_NAME],
            CONF_LATITUDE: place[CONF_LATITUDE],
            CONF_LONGITUDE: place[CONF_LONGITUDE],
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Suggest Home Assistant's own home."""
        if user_input is not None:
            return self.async_create_entry(
                title="Weather Pro", data=self._data(user_input)
            )
        home = self.hass.config
        return self._form("user", home.location_name, home.latitude, home.longitude)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the name or the place."""
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            return self.async_update_reload_and_abort(
                entry, data=self._data(user_input)
            )
        old = entry.data
        return self._form(
            "reconfigure", old[CONF_NAME], old[CONF_LATITUDE], old[CONF_LONGITUDE]
        )
