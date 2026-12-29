"""The form: what the place is called, and where it is."""

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_LATITUDE, CONF_LOCATION, CONF_LONGITUDE, CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    LocationSelector,
    TextSelector,
)

from . import house
from .const import CONF_WATCHED, DOMAIN


class WeatherProConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up, or later move, the one place the app shows."""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowWithReload:
        """Offer the settings."""
        return WeatherProOptionsFlow()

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


class WeatherProOptionsFlow(OptionsFlowWithReload):
    """Pick what to watch when it rains."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Suggest what is watched now. An empty list turns the warnings off."""
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_WATCHED: user_input.get(CONF_WATCHED, [])}
            )
        watched = self.config_entry.options.get(CONF_WATCHED)
        if watched is None:
            watched = house.find(self.hass)
        picker = EntitySelector(
            EntitySelectorConfig(domain=list(house.WATCHED), multiple=True)
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Optional(CONF_WATCHED): picker}), {CONF_WATCHED: watched}
            ),
        )
